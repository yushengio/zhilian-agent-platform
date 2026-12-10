import csv
import io
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.csv_utils import csv_safe
from src.core.deps import get_current_user, require_permission
from src.core.exceptions import BizException, PermissionDeniedException
from src.infra.database import get_db
from src.modules.audit.service import audit_write_routes
from src.modules.conversation.model import Conversation, Message
from src.modules.usage.model import LLMUsageLog
from src.modules.usage.money import costs_by_currency
from src.modules.user.model import User

router = APIRouter(tags=["对话日志"])


async def _has_permission(user: User, code: str) -> bool:
    if user.is_superuser:
        return True
    return code in {p.code for role in user.roles for p in role.permissions}


def _date_range(start_date: date | None, end_date: date | None, period: str | None):
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    if start_date or end_date:
        if not start_date or not end_date or end_date < start_date:
            raise BizException(
                code=400, message="start_date 和 end_date 必须成对提供且范围有效"
            )
        start, end = start_date, end_date
    else:
        days = {"today": 1, "7d": 7, "30d": 30, "90d": 90}.get(period or "7d")
        if days is None:
            raise BizException(code=400, message="period 仅支持 today、7d、30d、90d")
        start, end = today - timedelta(days=days - 1), today
    if (end - start).days + 1 > 366:
        raise BizException(code=400, message="时间范围不能超过 366 天")
    # MySQL 数据库存储 UTC；使用 Python 边界计算，避免依赖未加载的时区表。
    utc_start = datetime.combine(start - timedelta(days=0), time.min) - timedelta(
        hours=8
    )
    utc_end = datetime.combine(end + timedelta(days=1), time.min) - timedelta(hours=8)
    return start, end, utc_start, utc_end


def _filters(
    query,
    *,
    keyword=None,
    agent_id=None,
    user_id=None,
    status=None,
    source=None,
    satisfaction=None,
    tag=None,
    start=None,
    end=None,
):
    if keyword:
        pattern = f"%{keyword}%"
        query = query.where(
            or_(
                Conversation.title.like(pattern),
                exists(
                    select(Message.id).where(
                        Message.conversation_id == Conversation.id,
                        Message.content.like(pattern),
                    )
                ),
            )
        )
    if agent_id is not None:
        query = query.where(Conversation.agent_id == agent_id)
    if user_id is not None:
        query = query.where(Conversation.user_id == user_id)
    if status:
        query = query.where(Conversation.status == status)
    if source:
        query = query.where(Conversation.source == source)
    if satisfaction == "none":
        query = query.where(Conversation.satisfaction.is_(None))
    elif satisfaction:
        query = query.where(Conversation.satisfaction == satisfaction)
    if tag:
        query = query.where(Conversation.tags.contains([tag]))
    if start:
        query = query.where(Conversation.created_at >= start)
    if end:
        query = query.where(Conversation.created_at < end)
    return query


async def _bill_costs(db: AsyncSession, resource_column, ids):
    """按原始账单归属聚合，不根据时间或当前模型猜测旧消息关联。"""
    if not ids:
        return {}
    rows = (
        (
            await db.execute(
                select(
                    resource_column.label("resource_id"),
                    LLMUsageLog.currency,
                    func.sum(LLMUsageLog.cost).label("cost"),
                )
                .where(resource_column.in_(ids))
                .group_by(resource_column, LLMUsageLog.currency)
            )
        )
        .mappings()
        .all()
    )
    grouped = {}
    for row in rows:
        grouped.setdefault(row["resource_id"], []).append(row)
    return {
        resource_id: costs_by_currency(records)
        for resource_id, records in grouped.items()
    }


def _cost_fields(bills, cached_cost, *, field):
    # 有账单时只表达账单事实；无账单的历史缓存没有可靠币种，不能默认为人民币。
    amounts = (
        bills
        if bills is not None
        else ({"UNKNOWN": str(Decimal(cached_cost))} if cached_cost else {})
    )
    return {
        field: amounts.get("CNY", "0"),
        "currency": "CNY",
        "costs_by_currency": amounts,
        "cost_source": "usage_logs" if bills is not None else "legacy_cache",
    }


async def _items(db: AsyncSession, rows):
    result = []
    ids = [row.id for row in rows]
    bills = await _bill_costs(db, LLMUsageLog.conversation_id, ids)
    aggregates = {}
    if ids:
        stats = (
            await db.execute(
                select(
                    Message.conversation_id,
                    func.avg(
                        case(
                            (Message.role == "assistant", Message.latency_ms),
                            else_=None,
                        )
                    ).label("avg_latency"),
                    func.max(case((Message.status == "error", 1), else_=0)).label(
                        "has_error"
                    ),
                    func.max(case((Message.feedback == "dislike", 1), else_=0)).label(
                        "has_dislike"
                    ),
                )
                .where(Message.conversation_id.in_(ids))
                .group_by(Message.conversation_id)
            )
        ).all()
        aggregates = {s.conversation_id: s for s in stats}
    users = (
        {
            u.id: u.username
            for u in (
                await db.scalars(
                    select(User).where(
                        User.id.in_([r.user_id for r in rows if r.user_id])
                    )
                )
            ).all()
        }
        if rows
        else {}
    )
    for row in rows:
        agg = aggregates.get(row.id)
        result.append(
            {
                "id": row.id,
                "title": row.title,
                "agent_id": row.agent_id,
                "agent_name": row.agent_name,
                "agent_version": row.agent_version,
                "user_id": row.user_id,
                "user_name": users.get(row.user_id),
                "source": row.source,
                "status": row.status,
                "message_count": row.message_count,
                "total_tokens": row.total_tokens,
                **_cost_fields(bills.get(row.id), row.total_cost, field="total_cost"),
                "avg_latency_ms": int(agg.avg_latency or 0) if agg else 0,
                "satisfaction": row.satisfaction,
                "tags": row.tags or [],
                "has_error": bool(agg and agg.has_error),
                "has_negative_feedback": bool(agg and agg.has_dislike),
                "created_at": row.created_at,
                "last_message_at": row.last_message_at,
            }
        )
    return result


async def _list(
    db,
    *,
    page=1,
    page_size=20,
    keyword=None,
    agent_id=None,
    user_id=None,
    status=None,
    source=None,
    satisfaction=None,
    tag=None,
    start_date=None,
    end_date=None,
    period=None,
    sort="last_message_at",
):
    _, _, start, end = (
        _date_range(start_date, end_date, period)
        if start_date or end_date or period
        else (None, None, None, None)
    )
    query = _filters(
        select(Conversation),
        keyword=keyword,
        agent_id=agent_id,
        user_id=user_id,
        status=status,
        source=source,
        satisfaction=satisfaction,
        tag=tag,
        start=start,
        end=end,
    )
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {
        "last_message_at": Conversation.last_message_at,
        "total_tokens": Conversation.total_tokens,
        "total_cost": Conversation.total_cost,
    }.get(sort)
    if order is None:
        raise BizException(code=400, message="sort 值无效")
    if sort == "total_cost":
        # 历史缓存可能曾混币，排序也必须依据人民币原始账单，未知费用不算人民币。
        cny_costs = (
            select(
                LLMUsageLog.conversation_id.label("conversation_id"),
                func.sum(LLMUsageLog.cost).label("cost"),
            )
            .where(LLMUsageLog.currency == "CNY")
            .group_by(LLMUsageLog.conversation_id)
            .subquery()
        )
        query = query.outerjoin(
            cny_costs, cny_costs.c.conversation_id == Conversation.id
        )
        order = func.coalesce(cny_costs.c.cost, 0)
    rows = list(
        (
            await db.scalars(
                query.order_by(order.desc(), Conversation.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    return PageResult(
        items=await _items(db, rows), total=total, page=page, page_size=page_size
    )


@router.get("/conversations")
async def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None,
    agent_id: int | None = None,
    user_id: int | None = None,
    status: str | None = None,
    source: str | None = None,
    satisfaction: str | None = None,
    tag: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
    sort: str = "last_message_at",
    mine: bool = False,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not await _has_permission(user, "conversation:read"):
        if not mine:
            raise PermissionDeniedException(
                "无权限: conversation:read（个人对话请指定 mine=true）"
            )
        user_id = user.id
    elif mine:
        user_id = user.id
    result = await _list(
        db,
        page=page,
        page_size=page_size,
        keyword=keyword,
        agent_id=agent_id,
        user_id=user_id,
        status=status,
        source=source,
        satisfaction=satisfaction,
        tag=tag,
        start_date=start_date,
        end_date=end_date,
        period=period,
        sort=sort,
    )
    return ResponseSchema(data=result)


@router.get(
    "/conversations/tags",
    dependencies=[Depends(require_permission("conversation:read"))],
)
async def conversation_tags(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Conversation.tags).where(Conversation.tags.is_not(None))
        )
    ).all()
    counts = {}
    for (tags,) in rows:
        for tag in set(tags or []):
            counts[tag] = counts.get(tag, 0) + 1
    return ResponseSchema(
        data=[{"tag": k, "count": v} for k, v in sorted(counts.items())]
    )


@router.get("/conversations/{conversation_id}")
async def conversation_detail(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = await db.get(Conversation, conversation_id)
    if row is None:
        raise BizException(code=404, message="对话不存在")
    if not await _has_permission(user, "conversation:read") and row.user_id != user.id:
        raise PermissionDeniedException("无权查看此对话")
    item = (await _items(db, [row]))[0]
    item["variables"] = row.variables
    messages = (
        await db.scalars(
            select(Message)
            .where(Message.conversation_id == row.id)
            .order_by(Message.created_at, Message.id)
        )
    ).all()
    message_bills = await _bill_costs(
        db, LLMUsageLog.message_id, [m.id for m in messages]
    )
    item["messages"] = [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "reasoning_content": m.reasoning_content,
            "tool_calls": m.tool_calls,
            "tool_call_id": m.tool_call_id,
            "model_name": m.model_name,
            "prompt_tokens": m.prompt_tokens,
            "completion_tokens": m.completion_tokens,
            "latency_ms": m.latency_ms,
            "first_token_ms": m.first_token_ms,
            **_cost_fields(message_bills.get(m.id), m.cost, field="cost"),
            "status": m.status,
            "error_message": m.error_message,
            "feedback": m.feedback,
            "feedback_comment": m.feedback_comment,
            "created_at": m.created_at,
        }
        for m in messages
    ]
    return ResponseSchema(data=item)


@router.get(
    "/messages/{message_id}/trace",
    dependencies=[Depends(require_permission("conversation:read"))],
)
async def message_trace(message_id: int, db: AsyncSession = Depends(get_db)):
    message = await db.get(Message, message_id)
    if message is None or message.role != "assistant":
        raise BizException(code=404, message="assistant 消息不存在")
    result = []
    tool_steps = {}
    for event in message.trace or []:
        kind = event.get("event")
        if kind == "retrieval":
            result.append(
                {
                    "type": "retrieval",
                    "name": "知识库检索",
                    "started_at": event.get("timestamp"),
                    "duration_ms": event.get("latency_ms", 0),
                    "detail": event,
                }
            )
        elif kind == "usage":
            result.append(
                {
                    "type": "llm",
                    "name": f"{event.get('model', 'LLM')} 第 {event.get('round', 1)} 轮",
                    "started_at": event.get("timestamp"),
                    "duration_ms": event.get("latency_ms", 0),
                    "detail": event,
                }
            )
        elif kind == "tool_call":
            step = {
                "type": "tool",
                "name": event.get("name", "工具调用"),
                "started_at": event.get("timestamp"),
                "duration_ms": 0,
                "detail": {"arguments": event.get("arguments", {}), "success": None},
            }
            result.append(step)
            tool_steps[event.get("id")] = step
        elif kind == "tool_result":
            step = tool_steps.get(event.get("id"))
            if step is not None:
                step["duration_ms"] = event.get("latency_ms", 0)
                step["detail"].update(
                    {
                        "output": event.get("output"),
                        "success": event.get("success"),
                        "error": event.get("error"),
                    }
                )
            else:
                result.append(
                    {
                        "type": "tool",
                        "name": event.get("name", "工具调用"),
                        "started_at": event.get("timestamp"),
                        "duration_ms": event.get("latency_ms", 0),
                        "detail": event,
                    }
                )
    return ResponseSchema(data=result)


@router.put(
    "/conversations/{conversation_id}/annotation",
    dependencies=[Depends(require_permission("conversation:annotate"))],
)
async def annotate_conversation(
    conversation_id: int, data: dict, db: AsyncSession = Depends(get_db)
):
    row = await db.get(Conversation, conversation_id)
    if row is None:
        raise BizException(code=404, message="对话不存在")
    satisfaction = data.get("satisfaction")
    if satisfaction not in {None, "positive", "negative"}:
        raise BizException(code=400, message="satisfaction 值无效")
    tags = data.get("tags", [])
    if (
        not isinstance(tags, list)
        or len(tags) > 10
        or any(not isinstance(t, str) or len(t) > 20 for t in tags)
    ):
        raise BizException(code=400, message="标签最多 10 个且每个不超过 20 字符")
    row.satisfaction, row.tags = satisfaction, list(dict.fromkeys(t for t in tags if t))
    await db.commit()
    return ResponseSchema(data={"satisfaction": row.satisfaction, "tags": row.tags})


@router.post("/messages/{message_id}/feedback")
async def message_feedback(
    message_id: int,
    data: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    message = await db.get(Message, message_id)
    if message is None or message.role != "assistant":
        raise BizException(code=404, message="assistant 消息不存在")
    conversation = await db.get(Conversation, message.conversation_id)
    if conversation.user_id != user.id and not await _has_permission(
        user, "conversation:annotate"
    ):
        raise PermissionDeniedException("只能评价自己发起的对话")
    feedback, comment = data.get("feedback"), data.get("comment")
    if feedback not in {None, "like", "dislike"} or (
        comment is not None and (not isinstance(comment, str) or len(comment) > 500)
    ):
        raise BizException(code=400, message="反馈内容无效")
    message.feedback, message.feedback_comment = feedback, comment
    await db.commit()
    return ResponseSchema(data={"feedback": feedback, "comment": comment})


@router.get(
    "/conversations/{conversation_id}/export",
    dependencies=[Depends(require_permission("conversation:export"))],
)
async def export_conversation(
    conversation_id: int, format: str = "json", db: AsyncSession = Depends(get_db)
):
    row = await db.get(Conversation, conversation_id)
    if row is None:
        raise BizException(code=404, message="对话不存在")
    detail = await conversation_detail(
        conversation_id, db, User(id=0, is_superuser=True)
    )
    payload = detail.model_dump(mode="json")["data"]
    extension = "md" if format == "markdown" else format
    if format == "json":
        body, media = (
            json.dumps(payload, ensure_ascii=False, indent=2),
            "application/json; charset=utf-8",
        )
    elif format == "markdown":
        lines = [
            f"# {row.title or f'对话 {row.id}'}",
            "",
            f"Agent：{row.agent_name}",
            f"创建时间：{row.created_at}",
            "",
        ]
        for message in payload["messages"]:
            lines += [f"## {message['role']} · {message['created_at']}", ""]
            if message.get("tool_calls"):
                lines.append(
                    "> 工具调用："
                    + json.dumps(message["tool_calls"], ensure_ascii=False)
                )
            lines += [message["content"], ""]
        body, media = "\n".join(lines), "text/markdown; charset=utf-8"
    else:
        raise BizException(code=400, message="format 仅支持 json 或 markdown")
    filename = f"conversation-{row.id}.{extension}"
    return Response(
        body,
        media_type=media,
        headers={
            "Content-Disposition": f"attachment; filename=\"conversation-{row.id}.{extension}\"; filename*=UTF-8''{quote(filename)}"
        },
    )


@router.post(
    "/conversations/export",
    dependencies=[Depends(require_permission("conversation:export"))],
)
async def export_conversations(data: dict, db: AsyncSession = Depends(get_db)):
    filters = {
        k: data.get(k)
        for k in (
            "keyword",
            "agent_id",
            "user_id",
            "status",
            "source",
            "satisfaction",
            "tag",
        )
    }
    start_date = (
        date.fromisoformat(data["start_date"]) if data.get("start_date") else None
    )
    end_date = date.fromisoformat(data["end_date"]) if data.get("end_date") else None
    result = await _list(
        db,
        page=1,
        page_size=10000,
        start_date=start_date,
        end_date=end_date,
        period=data.get("period"),
        **filters,
    )
    if result.total > 10000:
        raise BizException(code=400, message="超过 10000 条，请缩小导出范围")

    def rows():
        stream = io.StringIO()
        stream.write("\ufeff")
        writer = csv.writer(stream)
        writer.writerow(
            [
                "id",
                "title",
                "agent_name",
                "user_name",
                "status",
                "total_tokens",
                "currency",
                "total_cost",
                "cost_source",
                "created_at",
            ]
        )
        for item in result.items:
            for currency, amount in (
                item.get("costs_by_currency") or {"CNY": "0"}
            ).items():
                writer.writerow(
                    [
                        item.get("id"),
                        csv_safe(item.get("title")),
                        csv_safe(item.get("agent_name")),
                        csv_safe(item.get("user_name")),
                        csv_safe(item.get("status")),
                        item.get("total_tokens"),
                        currency,
                        amount,
                        item.get("cost_source"),
                        item.get("created_at"),
                    ]
                )
            yield stream.getvalue()
            stream.seek(0)
            stream.truncate(0)

    return StreamingResponse(
        rows(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=conversations.csv"},
    )


audit_write_routes(router, "conversation")
