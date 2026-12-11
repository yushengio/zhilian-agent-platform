import json
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, get_current_user, require_permission
from src.core.exceptions import BizException
from src.infra.database import get_db
from src.infra.redis_cache import get_redis_client
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
from src.modules.agent.variables import RequestVariables
from src.modules.api_key.model import ApiKey
from src.modules.api_key.service import create_api_key, validate_api_key
from src.modules.audit.service import audit, audit_write_routes
from src.modules.user.model import User

router = APIRouter(prefix="/api-keys", tags=["API Key"])
open_router = APIRouter(prefix="/open/agents", tags=["Open API"])


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    agent_ids: list[int] = []
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10000)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ApiKeyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    agent_ids: list[int] | None = None
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=10000)
    status: str | None = None


class OpenChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    stream: bool = True
    variables: RequestVariables | None = None


def _read(key: ApiKey):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return {
        "id": key.id,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "agent_ids": key.agent_ids or [],
        "rate_limit_per_minute": key.rate_limit_per_minute,
        "status": "expired" if key.expires_at and key.expires_at <= now else key.status,
        "expires_at": key.expires_at,
        "last_used_at": key.last_used_at,
        "usage_count": key.usage_count,
        "created_at": key.created_at,
    }


@router.get("", dependencies=[Depends(require_permission("apikey:read"))])
async def list_api_keys(
    params: PageParams = Depends(),
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(ApiKey)
    if params.keyword:
        query = query.where(ApiKey.name.like(f"%{params.keyword}%"))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if status == "expired":
        query = query.where(ApiKey.expires_at.is_not(None), ApiKey.expires_at <= now)
    elif status:
        query = query.where(ApiKey.status == status, (ApiKey.expires_at.is_(None)) | (ApiKey.expires_at > now))
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        (
            await db.scalars(
                query.order_by(ApiKey.id.desc())
                .offset(params.offset)
                .limit(params.page_size)
            )
        ).all()
    )
    items = [_read(row) for row in rows]
    return ResponseSchema(
        data=PageResult(
            items=items, total=total, page=params.page, page_size=params.page_size
        )
    )


@router.post("", dependencies=[Depends(require_permission("apikey:create"))])
async def create_key(
    data: ApiKeyCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if data.agent_ids:
        found = set(
            (
                await db.scalars(select(Agent.id).where(Agent.id.in_(data.agent_ids)))
            ).all()
        )
        if found != set(data.agent_ids):
            raise BizException(code=400, message="Agent 范围包含不存在的 ID")
    key, secret = await create_api_key(
        db,
        name=data.name,
        agent_ids=data.agent_ids,
        rate_limit_per_minute=data.rate_limit_per_minute,
        expires_in_days=data.expires_in_days,
        created_by=user.id,
    )
    await audit(
        request,
        user,
        "create",
        "apikey",
        resource_id=key.id,
        resource_name=key.name,
        detail={
            "fields": ["name", "agent_ids", "rate_limit_per_minute", "expires_in_days"]
        },
    )
    return ResponseSchema(data={**_read(key), "key": secret})


@router.put("/{key_id}", dependencies=[Depends(require_permission("apikey:update"))])
async def update_key(
    key_id: int,
    data: ApiKeyUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    key = await db.get(ApiKey, key_id)
    if key is None:
        raise BizException(code=404, message="API Key 不存在")
    values = data.model_dump(exclude_unset=True)
    if values.get("status") not in {None, "active", "disabled"}:
        raise BizException(code=400, message="状态无效")
    if values.get("agent_ids"):
        found = set(
            (
                await db.scalars(
                    select(Agent.id).where(Agent.id.in_(values["agent_ids"]))
                )
            ).all()
        )
        if found != set(values["agent_ids"]):
            raise BizException(code=400, message="Agent 范围包含不存在的 ID")
    for field, value in values.items():
        setattr(key, field, value)
    await db.commit()
    await db.refresh(key)
    await audit(
        request,
        user,
        "update",
        "apikey",
        resource_id=key.id,
        resource_name=key.name,
        detail={"fields": list(values)},
    )
    return ResponseSchema(data=_read(key))


@router.delete("/{key_id}", dependencies=[Depends(require_permission("apikey:delete"))])
async def delete_key(
    key_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    key = await db.get(ApiKey, key_id)
    if key is None:
        raise BizException(code=404, message="API Key 不存在")
    name = key.name
    await db.delete(key)
    await db.commit()
    await audit(
        request, user, "delete", "apikey", resource_id=key_id, resource_name=name
    )
    return ResponseSchema(message="API Key 已删除")


@open_router.post("/{agent_id}/chat", summary="Open Agent chat")
async def open_agent_chat(
    agent_id: int,
    data: OpenChatRequest,
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis_client),
):
    if not authorization or not authorization.startswith("Bearer cg_live_"):
        raise HTTPException(status_code=401, detail="需要有效的 API Key")
    key = await validate_api_key(db, authorization.removeprefix("Bearer "))
    if key.agent_ids and agent_id not in key.agent_ids:
        raise HTTPException(status_code=403, detail="API Key 无权调用此 Agent")
    minute = int(time.time() // 60)
    rate_key = f"ratelimit:apikey:{key.id}:{minute}"
    counter = await redis.incr(rate_key)
    if counter == 1:
        await redis.expire(rate_key, 60)
    if counter > key.rate_limit_per_minute:
        raise HTTPException(
            status_code=429,
            detail="API Key 请求频率超限",
            headers={"Retry-After": "60"},
        )
    agent = await db.get(Agent, agent_id)
    if agent is None or agent.status != "active":
        raise BizException(code=400, message="Agent 不存在或未启动")
    version = await db.scalar(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent_id, AgentVersion.is_current.is_(True)
        )
    )
    if version is None:
        raise BizException(code=400, message="Agent 尚未发布版本")
    if data.conversation_id is not None:
        from src.modules.conversation.model import Conversation

        existing = await db.scalar(
            select(Conversation).where(
                Conversation.id == data.conversation_id,
                Conversation.api_key_id == key.id,
                Conversation.agent_id == agent_id,
                Conversation.source == "api",
            )
        )
        if existing is None:
            raise HTTPException(status_code=404, detail="对话不存在或不属于此 API Key")
    context = await prepare_agent_chat(
        db,
        agent_id,
        None,
        message=data.message,
        conversation_id=data.conversation_id,
        use_draft=False,
        variables=data.variables,
        source="api",
        api_key_id=key.id,
    )
    await redis.incr(f"apikey:usage:{key.id}")
    await redis.set(
        f"apikey:last-used:{key.id}",
        datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        ex=86400,
    )

    # 使用量在 Redis 汇总，后台每分钟批量写回以避免每次 API 调用更新数据库。
    async def public_events():
        async for event in stream_agent_chat(context, data.message):
            name = event.split("\n", 1)[0].removeprefix("event: ")
            if name in {"conversation", "token", "done", "error"}:
                yield event

    if data.stream:
        return StreamingResponse(
            public_events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    content = ""
    conversation_id = context.conversation_id
    message_id = None
    usage = {}
    latency = 0
    async for event in public_events():
        lines = event.splitlines()
        name = lines[0].removeprefix("event: ")
        payload = json.loads(lines[1].removeprefix("data: ")) if len(lines) > 1 else {}
        if name == "token":
            content += payload.get("delta", "")
        elif name == "done":
            message_id = payload.get("message_id")
            usage = {
                "total_tokens": payload.get("total_tokens", 0),
                "cost": payload.get("cost"),
            }
            latency = payload.get("latency_ms", 0)
        elif name == "error":
            raise BizException(
                code=500, message=payload.get("message", "Agent 对话失败")
            )
    return {
        "conversation_id": conversation_id,
        "message_id": message_id,
        "content": content,
        "usage": usage,
        "latency_ms": latency,
    }


audit_write_routes(router, "apikey")
