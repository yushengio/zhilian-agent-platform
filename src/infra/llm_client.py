import asyncio
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, AsyncIterator

from loguru import logger
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    DefaultAsyncHttpxClient,
    RateLimitError,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.exceptions import BizException
from src.modules.model.capabilities import normalize_capabilities
from src.modules.model.model import LLMModel
from src.modules.provider.schema import SUPPORTED_PROVIDER_TYPES
from src.modules.provider.service import ProviderService
from src.modules.usage.service import UsageContext, record_usage


@dataclass
class LLMTarget:
    provider_id: int
    provider_type: str
    base_url: str
    api_key: str | None
    model_db_id: int
    model_name: str
    input_price: Decimal
    output_price: Decimal
    currency: str
    capabilities: list[str]
    context_length: int = 128000


@dataclass
class ChatResult:
    content: str
    reasoning_content: str = ""
    tool_calls: list[dict[str, Any]] | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    usage_estimated: bool = False
    latency_ms: int = 0


@dataclass
class ChatChunk:
    content: str = ""
    reasoning_content: str = ""
    tool_calls: list[dict[str, Any]] | None = None
    usage: dict[str, int] | None = None
    usage_estimated: bool = False
    latency_ms: int | None = None
    first_token_ms: int | None = None
    done: bool = False


class LLMOutputLimitError(BizException):
    """截断工具调用携带当轮用量，供运行时持久化失败消息。"""

    def __init__(self, chunk: ChatChunk):
        super().__init__(code=502, message="工具参数因输出上限被截断，请提高 max_tokens 后重试")
        self.chunk = chunk


def calculate_cost(
    prompt_tokens: int,
    completion_tokens: int,
    input_price: Decimal,
    output_price: Decimal,
) -> Decimal:
    cost = Decimal(prompt_tokens) / Decimal(1000) * input_price
    cost += Decimal(completion_tokens) / Decimal(1000) * output_price
    return cost.quantize(Decimal("0.000001"))


def _estimate_text_tokens(text: str) -> int:
    if not text:
        return 0
    # 以字符数估算，中文输入的偏差相对较小；估算值会显式标记。
    return max(1, (len(text) + 2) // 3)


def _estimate_prompt_tokens(messages: list[dict[str, Any]]) -> int:
    return sum(
        _estimate_text_tokens(str(message.get("content") or "")) for message in messages
    )


def _supported_tools(
    target: LLMTarget, tools: list[dict[str, Any]] | None
) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    if "function_call" in normalize_capabilities(target.capabilities):
        return tools
    logger.warning(f"模型不支持工具调用，忽略 tools: model_id={target.model_db_id}")
    return None


def _classify_error(exc: Exception) -> tuple[str, str, bool]:
    status_code = getattr(exc, "status_code", None)
    if isinstance(exc, AuthenticationError) or status_code in (401, 403):
        return "authentication", "模型服务认证失败，请检查供应商 API Key", False
    if isinstance(exc, RateLimitError) or status_code == 429:
        return "rate_limit", "模型服务限流或额度不足，请稍后重试", True
    if isinstance(exc, APITimeoutError) or "timeout" in type(exc).__name__.lower():
        return "timeout", "模型请求超时，请稍后重试", False
    if (
        isinstance(exc, APIConnectionError)
        or "connection" in type(exc).__name__.lower()
    ):
        return "connection", "无法连接模型服务，请检查供应商地址", False
    if (
        isinstance(exc, APIStatusError)
        and status_code is not None
        and status_code >= 500
    ):
        return "server_error", "模型服务暂时不可用，请稍后重试", True
    return "other", "模型调用失败，请检查模型配置后重试", False


def _safe_error_detail(exc: Exception, api_key: str | None) -> str:
    detail = str(exc)
    if api_key:
        detail = detail.replace(api_key, "[REDACTED]")
    return detail[:500]


def _context(
    target: LLMTarget, source: str, usage_context: UsageContext | None
) -> UsageContext:
    context = usage_context or UsageContext(source=source)
    context.provider_id = target.provider_id
    context.model_id = target.model_db_id
    context.model_name = target.model_name
    return context


async def resolve_target(db: AsyncSession, model_db_id: int) -> LLMTarget:
    model = await db.scalar(
        select(LLMModel)
        .options(selectinload(LLMModel.provider))
        .where(LLMModel.id == model_db_id)
    )
    if model is None:
        raise BizException(code=41003, message="模型不存在")
    if model.status != "available":
        raise BizException(code=41004, message="模型当前不可用")
    from src.modules.usage.money import SUPPORTED_CURRENCIES

    if model.currency not in SUPPORTED_CURRENCIES:
        raise BizException(code=41006, message="历史模型币种和报价单位待确认，请先修复模型配置")
    provider = model.provider
    if provider.type not in SUPPORTED_PROVIDER_TYPES:
        raise BizException(code=41005, message="暂不支持该供应商类型")
    await ProviderService(db).validate_endpoint(provider.endpoint, provider.type)
    api_key = await ProviderService(db).get_api_key(provider.id)
    return LLMTarget(
        provider_id=provider.id,
        provider_type=provider.type,
        base_url=provider.endpoint.rstrip("/"),
        api_key=api_key,
        model_db_id=model.id,
        model_name=model.model_id,
        input_price=Decimal(str(model.input_price or 0)),
        output_price=Decimal(str(model.output_price or 0)),
        currency=model.currency,
        capabilities=normalize_capabilities([item for item in (model.capabilities or "").split(",") if item]),
        context_length=model.context_length,
    )


def _client(target: LLMTarget, timeout: int) -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=target.api_key or "local-no-key",
        base_url=target.base_url,
        timeout=timeout,
        max_retries=0,
        http_client=DefaultAsyncHttpxClient(follow_redirects=False),
    )


async def _record_error(
    context: UsageContext,
    target: LLMTarget,
    *,
    latency_ms: int,
    error_type: str,
    message: str,
    kind: str = "chat",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    status: str = "error",
) -> None:
    await record_usage(
        context,
        kind=kind,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost=calculate_cost(
            prompt_tokens, completion_tokens, target.input_price, target.output_price
        ),
        currency=target.currency,
        latency_ms=latency_ms,
        status=status,
        error_type=error_type,
        error_message=message,
    )


async def chat(
    target: LLMTarget,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    top_p: float | None = None,
    timeout: int = 60,
    source: str = "model_test",
    usage_context: UsageContext | None = None,
) -> ChatResult:
    from src.core.config import get_settings

    if get_settings().LLM_FAKE_MODE:
        content = "这是智链 Agent 平台的本地测试回答。"
        prompt_tokens = _estimate_prompt_tokens(messages)
        completion_tokens = _estimate_text_tokens(content)
        latency_ms = 1
        await record_usage(
            _context(target, source, usage_context),
            kind="chat",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            usage_estimated=True,
            cost=calculate_cost(
                prompt_tokens,
                completion_tokens,
                target.input_price,
                target.output_price,
            ),
            currency=target.currency,
            latency_ms=latency_ms,
            status="success",
        )
        return ChatResult(
            content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            usage_estimated=True,
            latency_ms=latency_ms,
        )
    context = _context(target, source, usage_context)
    request: dict[str, Any] = {"model": target.model_name, "messages": messages}
    # 新版 DeepSeek 默认开启思考；未声明 reasoning 的模型保持普通对话语义。
    # 否则 max_tokens=20 可能全部消耗于思考，工具后续轮次也需要额外回传思考内容。
    if target.provider_type == "deepseek" and "reasoning" not in target.capabilities:
        request["extra_body"] = {"thinking": {"type": "disabled"}}
    if temperature is not None:
        request["temperature"] = temperature
    if max_tokens is not None:
        request["max_tokens"] = max_tokens
    if top_p is not None:
        request["top_p"] = top_p
    supported_tools = _supported_tools(target, tools)
    if supported_tools:
        request["tools"] = supported_tools

    started = time.perf_counter()
    for attempt in range(3):
        try:
            async with _client(target, timeout) as client:
                response = await client.chat.completions.create(**request)
            latency_ms = int((time.perf_counter() - started) * 1000)
            choice = response.choices[0]
            content = choice.message.content or ""
            reasoning = getattr(choice.message, "reasoning_content", "") or ""
            tool_calls = [
                call.model_dump() for call in (choice.message.tool_calls or [])
            ] or None
            if response.usage:
                prompt_tokens = response.usage.prompt_tokens
                completion_tokens = response.usage.completion_tokens
                estimated = False
            else:
                prompt_tokens = _estimate_prompt_tokens(messages)
                completion_tokens = _estimate_text_tokens(content + reasoning)
                estimated = True
            await record_usage(
                context,
                kind="chat",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                usage_estimated=estimated,
                cost=calculate_cost(
                    prompt_tokens,
                    completion_tokens,
                    target.input_price,
                    target.output_price,
                ),
                currency=target.currency,
                latency_ms=latency_ms,
                status="success",
            )
            return ChatResult(
                content,
                reasoning,
                tool_calls,
                prompt_tokens,
                completion_tokens,
                estimated,
                latency_ms,
            )
        except Exception as exc:
            error_type, message, retryable = _classify_error(exc)
            latency_ms = int((time.perf_counter() - started) * 1000)
            logger.warning(
                f"LLM request failed: type={error_type}, model_id={target.model_db_id}, "
                f"detail={_safe_error_detail(exc, target.api_key)}"
            )
            if retryable and attempt < 2:
                await asyncio.sleep(2**attempt)
                continue
            await _record_error(
                context,
                target,
                latency_ms=latency_ms,
                error_type=error_type,
                message=message,
            )
            raise BizException(code=502, message=message) from None
    raise BizException(code=502, message="模型调用失败")


async def chat_stream(
    target: LLMTarget,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    top_p: float | None = None,
    timeout: int = 60,
    source: str = "model_test",
    usage_context: UsageContext | None = None,
) -> AsyncIterator[ChatChunk]:
    from src.core.config import get_settings

    if get_settings().LLM_FAKE_MODE:
        content = "这是智链 Agent 平台的本地测试回答。"
        prompt_tokens = _estimate_prompt_tokens(messages)
        completion_tokens = _estimate_text_tokens(content)
        context = _context(target, source, usage_context)
        await record_usage(
            context,
            kind="chat",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            usage_estimated=True,
            cost=calculate_cost(
                prompt_tokens,
                completion_tokens,
                target.input_price,
                target.output_price,
            ),
            currency=target.currency,
            latency_ms=1,
            first_token_ms=1,
            status="success",
        )
        for index, character in enumerate(content):
            if index:
                await asyncio.sleep(0.02)
            yield ChatChunk(
                content=character,
                first_token_ms=1 if index == 0 else None,
            )
        yield ChatChunk(
            usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
            usage_estimated=True,
            latency_ms=1,
            first_token_ms=1,
            done=True,
        )
        return
    context = _context(target, source, usage_context)
    request: dict[str, Any] = {
        "model": target.model_name,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    # 新版 DeepSeek 默认开启思考；未声明 reasoning 的模型保持普通对话语义。
    # 否则 max_tokens=20 可能全部消耗于思考，工具后续轮次也需要额外回传思考内容。
    if target.provider_type == "deepseek" and "reasoning" not in target.capabilities:
        request["extra_body"] = {"thinking": {"type": "disabled"}}
    if temperature is not None:
        request["temperature"] = temperature
    if max_tokens is not None:
        request["max_tokens"] = max_tokens
    if top_p is not None:
        request["top_p"] = top_p
    supported_tools = _supported_tools(target, tools)
    if supported_tools:
        request["tools"] = supported_tools

    started = time.perf_counter()
    first_token_ms = None
    produced = False
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    calls: dict[int, dict[str, Any]] = {}
    finish_reason = None
    prompt_tokens = completion_tokens = 0
    usage_estimated = False
    for attempt in range(3):
        try:
            async with _client(target, timeout) as client:
                stream = await client.chat.completions.create(**request)
                async for chunk in stream:
                    if chunk.usage is not None:
                        prompt_tokens = chunk.usage.prompt_tokens
                        completion_tokens = chunk.usage.completion_tokens
                    if not chunk.choices:
                        continue
                    chunk_finish_reason = getattr(chunk.choices[0], "finish_reason", None)
                    if chunk_finish_reason is not None:
                        finish_reason = chunk_finish_reason
                    delta = chunk.choices[0].delta
                    text = delta.content or ""
                    reasoning = getattr(delta, "reasoning_content", "") or ""
                    delta_calls = getattr(delta, "tool_calls", None) or []
                    if text or reasoning or delta_calls:
                        if first_token_ms is None:
                            first_token_ms = int((time.perf_counter() - started) * 1000)
                        produced = True
                    if text:
                        content_parts.append(text)
                    if reasoning:
                        reasoning_parts.append(reasoning)
                    for item in delta_calls:
                        index = item.index
                        assembled = calls.setdefault(
                            index,
                            {
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        if item.id:
                            assembled["id"] = item.id
                        if item.type:
                            assembled["type"] = item.type
                        function = item.function
                        if function and function.name:
                            assembled["function"]["name"] += function.name
                        if function and function.arguments:
                            assembled["function"]["arguments"] += function.arguments
                    if text or reasoning or delta_calls:
                        yield ChatChunk(content=text, reasoning_content=reasoning)
            break
        except (asyncio.CancelledError, GeneratorExit):
            latency_ms = int((time.perf_counter() - started) * 1000)
            estimated_prompt = prompt_tokens or _estimate_prompt_tokens(messages)
            estimated_completion = completion_tokens or _estimate_text_tokens(
                "".join(content_parts + reasoning_parts)
            )
            await record_usage(
                context,
                kind="chat",
                prompt_tokens=estimated_prompt,
                completion_tokens=estimated_completion,
                usage_estimated=prompt_tokens == 0,
                cost=calculate_cost(
                    estimated_prompt,
                    estimated_completion,
                    target.input_price,
                    target.output_price,
                ),
                currency=target.currency,
                latency_ms=latency_ms,
                first_token_ms=first_token_ms,
                status="cancelled",
            )
            raise
        except Exception as exc:
            error_type, message, retryable = _classify_error(exc)
            latency_ms = int((time.perf_counter() - started) * 1000)
            logger.warning(
                f"LLM stream failed: type={error_type}, model_id={target.model_db_id}, "
                f"detail={_safe_error_detail(exc, target.api_key)}"
            )
            if retryable and attempt < 2 and not produced:
                await asyncio.sleep(2**attempt)
                continue
            await _record_error(
                context,
                target,
                latency_ms=latency_ms,
                error_type=error_type,
                message=message,
            )
            raise BizException(code=502, message=message) from None
    else:
        raise BizException(code=502, message="模型调用失败")

    if prompt_tokens == 0 and completion_tokens == 0:
        prompt_tokens = _estimate_prompt_tokens(messages)
        completion_tokens = _estimate_text_tokens(
            "".join(content_parts + reasoning_parts)
        )
        usage_estimated = True
    latency_ms = int((time.perf_counter() - started) * 1000)
    # 工具参数达到输出上限时不能交给运行时继续尝试，避免反复重发残缺 JSON。
    truncated_tool = bool(calls) and finish_reason == "length"
    truncated_message = "工具参数因输出上限被截断，请提高 max_tokens 后重试"
    await record_usage(
        context,
        kind="chat",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        usage_estimated=usage_estimated,
        cost=calculate_cost(
            prompt_tokens, completion_tokens, target.input_price, target.output_price
        ),
        currency=target.currency,
        latency_ms=latency_ms,
        first_token_ms=first_token_ms,
        status="error" if truncated_tool else "success",
        error_type="output_limit" if truncated_tool else None,
        error_message=truncated_message if truncated_tool else None,
    )
    final_chunk = ChatChunk(
        tool_calls=[calls[index] for index in sorted(calls)] or None,
        usage={
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
        usage_estimated=usage_estimated,
        latency_ms=latency_ms,
        first_token_ms=first_token_ms,
        done=True,
    )
    if truncated_tool:
        raise LLMOutputLimitError(final_chunk)
    yield final_chunk
