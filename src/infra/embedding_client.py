import asyncio
import hashlib
import math
import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from loguru import logger
from openai import APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError

from src.core.config import get_settings
from src.core.exceptions import BizException
from src.modules.usage.service import UsageContext, record_usage


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]
    total_tokens: int
    usage_estimated: bool


def _estimate_tokens(texts: list[str]) -> int:
    return sum(max(1, (len(text) + 2) // 3) for text in texts)


def _embedding_cost(tokens: int, price_per_1k: float) -> Decimal:
    return (Decimal(tokens) / Decimal(1000) * Decimal(str(price_per_1k))).quantize(
        Decimal("0.000001"),
        rounding=ROUND_HALF_UP,
    )


def _is_retryable(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    return isinstance(exc, RateLimitError) or (
        status_code is not None and (status_code == 429 or status_code >= 500)
    )


def _error_message(exc: Exception) -> tuple[str, str]:
    status_code = getattr(exc, "status_code", None)
    if isinstance(exc, RateLimitError) or status_code == 429:
        return "rate_limit", "向量化服务限流或额度不足，请稍后重试"
    if isinstance(exc, APITimeoutError) or "timeout" in type(exc).__name__.lower():
        return "timeout", "向量化请求超时，请稍后重试"
    if (
        isinstance(exc, APIStatusError)
        and status_code is not None
        and status_code >= 500
    ):
        return "server_error", "向量化服务暂时不可用，请稍后重试"
    return "other", "向量化失败，请检查配置后重试"


def _safe_error_detail(exc: Exception, api_key: str) -> str:
    detail = str(exc).replace(api_key, "[REDACTED]") if api_key else str(exc)
    return detail[:500]


async def embed_texts(
    texts: list[str],
    *,
    source: str,
    usage_context: UsageContext | None = None,
    timeout: int = 60,
    model_name: str | None = None,
    dimensions: int | None = None,
) -> EmbeddingResult:
    if any(not text.strip() for text in texts):
        raise ValueError("向量化输入不能包含空字符串")
    if not texts:
        return EmbeddingResult(vectors=[], total_tokens=0, usage_estimated=False)

    settings = get_settings()
    selected_model = model_name or settings.EMBEDDING_MODEL
    selected_dimensions = dimensions or settings.EMBEDDING_DIM
    context = usage_context or UsageContext(source=source)
    context.model_name = selected_model
    if settings.LLM_FAKE_MODE:
        prompt_tokens = _estimate_tokens(texts)
        vectors = []
        for text in texts:
            seed = hashlib.sha256(text.encode("utf-8")).digest()
            values = [
                ((seed[index % len(seed)] / 255.0) * 2.0) - 1.0
                for index in range(selected_dimensions)
            ]
            norm = math.sqrt(sum(value * value for value in values)) or 1.0
            vectors.append([value / norm for value in values])
        await record_usage(
            context,
            kind="embedding",
            prompt_tokens=prompt_tokens,
            completion_tokens=0,
            usage_estimated=True,
            cost=_embedding_cost(prompt_tokens, settings.EMBEDDING_PRICE_PER_1K),
            currency="CNY",
            latency_ms=1,
            status="success",
        )
        return EmbeddingResult(
            vectors=vectors, total_tokens=prompt_tokens, usage_estimated=True
        )
    vectors: list[list[float] | None] = [None] * len(texts)
    prompt_tokens = 0
    usage_estimated = False
    started = time.perf_counter()
    client = AsyncOpenAI(
        api_key=settings.EMBEDDING_API_KEY or "local-no-key",
        base_url=settings.EMBEDDING_BASE_URL,
        timeout=timeout,
        max_retries=0,
    )
    try:
        async with client:
            for start in range(0, len(texts), max(1, settings.EMBEDDING_BATCH_SIZE)):
                batch = texts[start : start + max(1, settings.EMBEDDING_BATCH_SIZE)]
                for attempt in range(3):
                    try:
                        response = await client.embeddings.create(
                            model=selected_model,
                            input=batch,
                            dimensions=selected_dimensions,
                        )
                        break
                    except Exception as exc:
                        error_type, message = _error_message(exc)
                        if _is_retryable(exc) and attempt < 2:
                            await asyncio.sleep(2**attempt)
                            continue
                        latency_ms = int((time.perf_counter() - started) * 1000)
                        estimate = _estimate_tokens(texts)
                        await record_usage(
                            context,
                            kind="embedding",
                            prompt_tokens=estimate,
                            completion_tokens=0,
                            usage_estimated=True,
                            cost=_embedding_cost(
                                estimate, settings.EMBEDDING_PRICE_PER_1K
                            ),
                            currency="CNY",
                            latency_ms=latency_ms,
                            status="error",
                            error_type=error_type,
                            error_message=message,
                        )
                        logger.warning(
                            f"Embedding request failed: type={error_type}, "
                            f"detail={_safe_error_detail(exc, settings.EMBEDDING_API_KEY)}"
                        )
                        raise BizException(code=502, message=message) from None
                else:
                    raise BizException(code=502, message="向量化失败")

                if response.usage:
                    prompt_tokens += response.usage.prompt_tokens
                else:
                    usage_estimated = True
                    prompt_tokens += _estimate_tokens(batch)
                for item in response.data:
                    if len(item.embedding) != selected_dimensions:
                        message = f"向量维度不匹配：期望 {selected_dimensions}，实际 {len(item.embedding)}"
                        latency_ms = int((time.perf_counter() - started) * 1000)
                        await record_usage(
                            context,
                            kind="embedding",
                            prompt_tokens=prompt_tokens,
                            completion_tokens=0,
                            usage_estimated=usage_estimated,
                            cost=_embedding_cost(
                                prompt_tokens, settings.EMBEDDING_PRICE_PER_1K
                            ),
                            currency="CNY",
                            latency_ms=latency_ms,
                            status="error",
                            error_type="dimension_mismatch",
                            error_message=message,
                        )
                        raise ValueError(message)
                    vectors[start + item.index] = item.embedding
    except ValueError:
        raise

    latency_ms = int((time.perf_counter() - started) * 1000)
    await record_usage(
        context,
        kind="embedding",
        prompt_tokens=prompt_tokens,
        completion_tokens=0,
        usage_estimated=usage_estimated,
        cost=_embedding_cost(prompt_tokens, settings.EMBEDDING_PRICE_PER_1K),
        currency="CNY",
        latency_ms=latency_ms,
        status="success",
    )
    return EmbeddingResult(
        vectors=[vector or [] for vector in vectors],
        total_tokens=prompt_tokens,
        usage_estimated=usage_estimated,
    )
