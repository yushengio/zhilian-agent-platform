import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.deps import get_current_user, require_permission
from src.core.exceptions import BizException
from src.infra.chat_limits import ChatLease, chat_quota
from src.infra.database import get_db
from src.infra.llm_client import chat_stream, resolve_target
from src.infra.redis_cache import get_redis_client
from src.modules.chat.schema import ChatStreamRequest
from src.modules.usage.service import UsageContext
from src.modules.user.model import User

router = APIRouter(prefix="/chat", tags=["模型对话测试"])


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/stream", dependencies=[Depends(require_permission("model:test"))])
async def stream_chat(
    body: ChatStreamRequest,
    request: Request,
    lease: ChatLease = Depends(chat_quota),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis_client),
    user: User = Depends(get_current_user),
):
    target = await resolve_target(db, body.model_id)
    conversation_id = body.conversation_id
    history: list[dict] = []
    history_key = ""
    if conversation_id is not None:
        history_key = f"chat:playground:{user.id}:{conversation_id}"
        stored = await redis.get(history_key)
        if stored:
            try:
                loaded = json.loads(stored)
                if isinstance(loaded, list):
                    history = [item for item in loaded if isinstance(item, dict)]
            except (TypeError, json.JSONDecodeError):
                history = []
    if not history_key or not history:
        conversation_id = int(await redis.incr("chat:playground:seq"))
        history_key = f"chat:playground:{user.id}:{conversation_id}"

    prior_system = next(
        (item.get("content", "") for item in history if item.get("role") == "system"),
        "",
    )
    system_prompt = body.system_prompt or prior_system
    prior = [item for item in history if item.get("role") != "system"]
    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(prior[-40:])
    messages.append({"role": "user", "content": body.message})
    usage_context = UsageContext(
        source="model_test", user_id=user.id, conversation_id=conversation_id
    )

    async def generate() -> AsyncIterator[str]:
        response_parts: list[str] = []
        reasoning_parts: list[str] = []
        stream = chat_stream(
            target,
            messages,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            usage_context=usage_context,
        )
        completed = False
        try:
            async for chunk in stream:
                if await request.is_disconnected():
                    raise asyncio.CancelledError
                if chunk.content or chunk.reasoning_content or chunk.tool_calls:
                    delta: dict = {}
                    if chunk.content:
                        response_parts.append(chunk.content)
                        delta["content"] = chunk.content
                    if chunk.reasoning_content:
                        reasoning_parts.append(chunk.reasoning_content)
                        delta["reasoning_content"] = chunk.reasoning_content
                    if chunk.tool_calls:
                        delta["tool_calls"] = chunk.tool_calls
                    yield _sse(
                        {
                            "conversation_id": conversation_id,
                            "choices": [{"delta": delta}],
                        }
                    )
                if chunk.done:
                    yield _sse(
                        {
                            "conversation_id": conversation_id,
                            "usage": chunk.usage or {},
                            "usage_estimated": chunk.usage_estimated,
                            "latency_ms": chunk.latency_ms or 0,
                            "first_token_ms": chunk.first_token_ms,
                        }
                    )
            assistant_message = {
                "role": "assistant",
                "content": "".join(response_parts),
            }
            if reasoning_parts:
                assistant_message["reasoning_content"] = "".join(reasoning_parts)
            recent_history = (
                prior + [{"role": "user", "content": body.message}, assistant_message]
            )[-40:]
            saved = (
                [{"role": "system", "content": system_prompt}] if system_prompt else []
            ) + recent_history
            await redis.set(
                history_key, json.dumps(saved, ensure_ascii=False), ex=2 * 60 * 60
            )
            completed = True
            yield "data: [DONE]\n\n"
        except asyncio.CancelledError:
            raise
        except BizException as exc:
            yield _sse(
                {"error": {"message": exc.message}, "conversation_id": conversation_id}
            )
            yield "data: [DONE]\n\n"
        except Exception:
            yield _sse(
                {
                    "error": {"message": "模型调用失败，请稍后重试"},
                    "conversation_id": conversation_id,
                }
            )
            yield "data: [DONE]\n\n"
        finally:
            if not completed:
                await stream.aclose()

    return StreamingResponse(
        lease.wrap(generate()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
