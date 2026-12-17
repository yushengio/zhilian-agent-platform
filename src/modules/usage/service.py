from dataclasses import dataclass
from decimal import Decimal

from loguru import logger

from src.infra.database import AsyncSessionLocal
from src.modules.usage.model import LLMUsageLog


@dataclass
class UsageContext:
    source: str
    user_id: int | None = None
    provider_id: int | None = None
    model_id: int | None = None
    model_name: str = ""
    agent_id: int | None = None
    conversation_id: int | None = None
    message_id: int | None = None
    knowledge_base_id: int | None = None
    document_id: int | None = None


async def record_usage(
    context: UsageContext,
    *,
    kind: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    usage_estimated: bool = False,
    cost: Decimal = Decimal("0"),
    currency: str = "CNY",
    latency_ms: int = 0,
    first_token_ms: int | None = None,
    status: str = "success",
    error_type: str | None = None,
    error_message: str | None = None,
) -> None:
    try:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                session.add(
                    LLMUsageLog(
                        source=context.source,
                        kind=kind,
                        user_id=context.user_id,
                        provider_id=context.provider_id,
                        model_id=context.model_id,
                        model_name=context.model_name,
                        agent_id=context.agent_id,
                        conversation_id=context.conversation_id,
                        message_id=context.message_id,
                        knowledge_base_id=context.knowledge_base_id,
                        document_id=context.document_id,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=prompt_tokens + completion_tokens,
                        usage_estimated=usage_estimated,
                        cost=cost,
                        currency=currency,
                        latency_ms=latency_ms,
                        first_token_ms=first_token_ms,
                        status=status,
                        error_type=error_type,
                        error_message=error_message,
                    )
                )
    except Exception as exc:
        logger.error(f"用量记录写入失败，异常类型: {type(exc).__name__}")
