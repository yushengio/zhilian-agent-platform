import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import ResponseSchema
from src.core.config import get_settings
from src.core.csv_utils import csv_safe
from src.core.deps import require_permission
from src.infra.database import get_db
from src.modules.agent.model import Agent
from src.modules.analytics.service import aggregate_range, normalize_record
from src.modules.conversation.model import Conversation, Message
from src.modules.usage.model import LLMUsageLog

router = APIRouter(
    prefix="/analytics",
    tags=["数据统计"],
    dependencies=[Depends(require_permission("analytics:read"))],
)


def _range(start_date, end_date, period):
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    if start_date or end_date:
        if not start_date or not end_date or end_date < start_date:
            raise ValueError("start_date 和 end_date 必须成对提供且有效")
        start, end = start_date, end_date
    else:
        days = {"today": 1, "7d": 7, "30d": 30, "90d": 90}.get(period or "7d")
        if days is None:
            raise ValueError("period 仅支持 today、7d、30d、90d")
        start, end = today - timedelta(days=days - 1), today
    if (end - start).days >= 366:
        raise ValueError("时间范围不能超过 366 天")
    return start, end


def _zeros(start, end):
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _aggregate(rows):
    return [normalize_record(row) for row in rows]


def _sum(records, key, *, kind=None):
    return sum(
        (
            Decimal(str(r[key] or 0))
            for r in records
            if kind is None or r["kind"] == kind
        ),
        Decimal(0),
    )


def _rate(part, total):
    return round(part / total, 4) if total else 0.0


async def _usage(db, start, end, agent_id=None, model_id=None):
    rows = _aggregate(
        await aggregate_range(db, start, end, agent_id=agent_id, model_id=model_id)
    )
    dates = _zeros(start, end)
    daily = []
    for day in dates:
        records = [r for r in rows if r["date"] == day]
        chat = [r for r in records if r["kind"] == "chat"]
        calls = sum(r["call_count"] for r in chat)
        daily.append(
            {
                "date": str(day),
                "calls": calls,
                "tokens": int(_sum(chat, "total_tokens")),
                "cost": str(_sum(records, "cost")),
                "avg_latency_ms": int(_sum(chat, "latency_ms_sum") / calls)
                if calls
                else 0,
                "success_rate": _rate(sum(r["success_count"] for r in chat), sum(r["success_count"] + r["error_count"] for r in chat)),
            }
        )
    chats = [r for r in rows if r["kind"] == "chat"]
    calls = sum(r["call_count"] for r in chats)
    prompt = int(_sum(chats, "prompt_tokens"))
    completion = int(_sum(chats, "completion_tokens"))
    first_count = sum(r["first_token_count"] for r in chats)
    conversation_count = (
        await db.scalar(
            select(func.count(func.distinct(LLMUsageLog.conversation_id))).where(
                LLMUsageLog.created_at
                >= datetime.combine(start, datetime.min.time()) - timedelta(hours=8),
                LLMUsageLog.created_at
                < datetime.combine(end + timedelta(days=1), datetime.min.time())
                - timedelta(hours=8),
                LLMUsageLog.kind == "chat",
                LLMUsageLog.conversation_id.is_not(None),
                *([LLMUsageLog.agent_id == agent_id] if agent_id is not None else []),
                *([LLMUsageLog.model_id == model_id] if model_id is not None else []),
            )
        )
        or 0
    )
    active_users = len({r["user_id"] for r in rows if r["user_id"]})
    agent_groups, model_groups, source_groups = (
        defaultdict(list),
        defaultdict(list),
        defaultdict(list),
    )
    for r in rows:
        agent_groups[r["agent_id"]].append(r)
        model_groups[(r["model_id"], r["model_name"])].append(r)
        source_groups[r["source"]].append(r)
    agent_names = (
        {
            a.id: a.name
            for a in (
                await db.scalars(
                    select(Agent).where(Agent.id.in_([k for k in agent_groups if k]))
                )
            ).all()
        }
        if agent_groups
        else {}
    )
    by_agent = [
        {
            "agent_id": aid or None,
            "agent_name": agent_names.get(aid, "已删除 Agent"),
            "calls": sum(x["call_count"] for x in group if x["kind"] == "chat"),
            "tokens": int(
                _sum([x for x in group if x["kind"] == "chat"], "total_tokens")
            ),
            "cost": str(_sum(group, "cost")),
            "success_rate": _rate(
                sum(x["success_count"] for x in group if x["kind"] == "chat"),
                sum(x["success_count"] + x["error_count"] for x in group if x["kind"] == "chat"),
            ),
            "avg_latency_ms": int(
                _sum([x for x in group if x["kind"] == "chat"], "latency_ms_sum")
                / max(1, sum(x["call_count"] for x in group if x["kind"] == "chat"))
            ),
        }
        for aid, group in agent_groups.items()
    ]
    by_agent.sort(key=lambda x: x["calls"], reverse=True)
    by_model = [
        {
            "model_id": mid or None,
            "model_name": name,
            "calls": sum(x["call_count"] for x in group if x["kind"] == "chat"),
            "tokens": int(
                _sum([x for x in group if x["kind"] == "chat"], "total_tokens")
            ),
            "cost": str(_sum(group, "cost")),
            "avg_latency_ms": int(
                _sum([x for x in group if x["kind"] == "chat"], "latency_ms_sum")
                / max(1, sum(x["call_count"] for x in group if x["kind"] == "chat"))
            ),
        }
        for (mid, name), group in model_groups.items()
    ]
    by_model.sort(key=lambda x: x["calls"], reverse=True)
    by_source = [
        {
            "source": source,
            "calls": sum(x["call_count"] for x in group if x["kind"] == "chat"),
            "tokens": int(_sum(group, "total_tokens")),
            "cost": str(_sum(group, "cost")),
        }
        for source, group in source_groups.items()
    ]
    overview = {
        "total_calls": calls,
        "cancelled_count": sum(r["cancelled_count"] for r in chats),
        "total_tokens": prompt + completion,
        "total_cost": str(_sum(rows, "cost")),
        "currency": "CNY",
        "avg_latency_ms": int(_sum(chats, "latency_ms_sum") / calls) if calls else 0,
        "avg_first_token_ms": int(_sum(chats, "first_token_ms_sum") / first_count)
        if first_count
        else 0,
        "success_rate": _rate(sum(r["success_count"] for r in chats), sum(r["success_count"] + r["error_count"] for r in chats)),
        "conversation_count": conversation_count,
        "active_user_count": active_users,
    }
    return {
        "range": {"start_date": str(start), "end_date": str(end)},
        "overview": overview,
        "daily": daily,
        "by_agent": by_agent[:20],
        "by_model": by_model[:20],
        "by_source": by_source,
    }


@router.get("/usage")
async def usage(
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
    agent_id: int | None = None,
    model_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    try:
        start, end = _range(start_date, end_date, period)
    except ValueError as exc:
        return ResponseSchema(code=400, message=str(exc))
    result = await _usage(db, start, end, agent_id, model_id)
    days = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    previous = await _usage(db, prev_start, prev_end, agent_id, model_id)
    for key, field in (
        ("total_calls", "total_calls"),
        ("total_tokens", "total_tokens"),
        ("total_cost", "total_cost"),
    ):
        old = previous["overview"][field]
        new = result["overview"][field]
        result["overview"].setdefault("compare", {})[key] = (
            round((float(new) - float(old)) / float(old), 4) if float(old) else None
        )
    return ResponseSchema(data=result)


@router.get("/cost")
async def cost(
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
    agent_id: int | None = None,
    model_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    try:
        start, end = _range(start_date, end_date, period)
    except ValueError as exc:
        return ResponseSchema(code=400, message=str(exc))
    rows = _aggregate(
        await aggregate_range(db, start, end, agent_id=agent_id, model_id=model_id)
    )
    groups = defaultdict(list)
    for r in rows:
        groups[r["model_name"]].append(r)
    chat = _sum(rows, "cost", kind="chat")
    embedding = _sum(rows, "cost", kind="embedding")
    total = chat + embedding
    daily = []
    for day in _zeros(start, end):
        items = [r for r in rows if r["date"] == day]
        c = _sum(items, "cost", kind="chat")
        e = _sum(items, "cost", kind="embedding")
        daily.append(
            {"date": str(day), "chat": str(c), "embedding": str(e), "total": str(c + e)}
        )
    model_data = [
        {
            "model_name": name,
            "cost": str(_sum(g, "cost")),
            "percentage": _rate(float(_sum(g, "cost")), float(total)),
            "calls": sum(r["call_count"] for r in g),
        }
        for name, g in groups.items()
    ]
    model_data.sort(key=lambda x: float(x["cost"]), reverse=True)
    now = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    month_start = now.replace(day=1)
    month_rows = _aggregate(
        await aggregate_range(
            db, month_start, now, agent_id=agent_id, model_id=model_id
        )
    )
    mtd = _sum(month_rows, "cost")
    days_in_month = calendar.monthrange(now.year, now.month)[1]
    from src.modules.system_settings.service import get_effective_values

    budget = Decimal(
        str(
            (await get_effective_values(db)).get(
                "monthly_budget_cny", get_settings().MONTHLY_BUDGET_CNY
            )
        )
    )
    days = (end - start).days + 1
    previous = _aggregate(
        await aggregate_range(
            db,
            start - timedelta(days=days),
            start - timedelta(days=1),
            agent_id=agent_id,
            model_id=model_id,
        )
    )
    previous_cost = _sum(previous, "cost")
    agents = (await _usage(db, start, end, agent_id, model_id))["by_agent"]
    result = {
        "range": {"start_date": str(start), "end_date": str(end)},
        "currency": "CNY",
        "overview": {
            "total_cost": str(total),
            "chat_cost": str(chat),
            "embedding_cost": str(embedding),
            "compare": round(
                (float(total) - float(previous_cost)) / float(previous_cost), 4
            )
            if previous_cost
            else None,
        },
        "daily": daily,
        "by_model": model_data[:20],
        "by_agent": [
            {
                "agent_id": x["agent_id"],
                "agent_name": x["agent_name"],
                "cost": x["cost"],
                "percentage": _rate(float(x["cost"]), float(total)),
            }
            for x in agents[:20]
        ],
        "forecast": {
            "month_to_date": str(mtd),
            "projected_month": str(mtd * days_in_month / max(1, now.day)),
            "method": "按本月日均费用线性外推",
        },
        "budget": {
            "monthly_budget": str(budget),
            "used_ratio": float(mtd / budget) if budget else 0,
        },
    }
    return ResponseSchema(data=result)


@router.get("/evaluation")
async def evaluation(
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
    agent_id: int | None = None,
    model_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    try:
        start, end = _range(start_date, end_date, period)
    except ValueError as exc:
        return ResponseSchema(code=400, message=str(exc))
    utc_start = datetime.combine(start, datetime.min.time()) - timedelta(hours=8)
    utc_end = datetime.combine(
        end + timedelta(days=1), datetime.min.time()
    ) - timedelta(hours=8)
    base = select(Conversation.id).where(
        Conversation.created_at >= utc_start, Conversation.created_at < utc_end
    )
    if agent_id is not None:
        base = base.where(Conversation.agent_id == agent_id)
    if model_id is not None:
        matched_conversations = select(LLMUsageLog.conversation_id).where(
            LLMUsageLog.model_id == model_id,
            LLMUsageLog.conversation_id.is_not(None),
            LLMUsageLog.created_at >= utc_start,
            LLMUsageLog.created_at < utc_end,
        )
        base = base.where(Conversation.id.in_(matched_conversations))
    messages = list(
        (
            await db.scalars(
                select(Message).where(
                    Message.conversation_id.in_(base), Message.role == "assistant"
                )
            )
        ).all()
    )
    feedback = [m for m in messages if m.feedback in {"like", "dislike"}]
    likes = sum(m.feedback == "like" for m in feedback)
    dislikes = len(feedback) - likes
    convs = list(
        (await db.scalars(select(Conversation).where(Conversation.id.in_(base)))).all()
    )
    annotated = [c for c in convs if c.satisfaction]
    errors = sum(m.status == "error" for m in messages)
    latency = [m.latency_ms for m in messages if m.latency_ms]
    daily = []
    for day in _zeros(start, end):
        group = [
            m
            for m in feedback
            if m.created_at
            and (m.created_at.replace(tzinfo=timezone.utc) + timedelta(hours=8)).date()
            == day
        ]
        n = sum(m.feedback == "like" for m in group)
        daily.append(
            {
                "date": str(day),
                "likes": n,
                "dislikes": len(group) - n,
                "like_rate": _rate(n, len(group)),
            }
        )
    tag_counts = defaultdict(int)
    for c in convs:
        for t in set(c.tags or []):
            tag_counts[t] += 1
    recent = sorted(
        (m for m in feedback if m.feedback == "dislike"),
        key=lambda m: m.created_at or datetime.min,
        reverse=True,
    )[:10]
    recent_data = []
    for m in recent:
        c = next((c for c in convs if c.id == m.conversation_id), None)
        if c:
            recent_data.append(
                {
                    "message_id": m.id,
                    "conversation_id": c.id,
                    "agent_name": c.agent_name,
                    "comment": m.feedback_comment,
                    "content_preview": m.content[:100],
                    "created_at": m.created_at,
                }
            )
    agent_data = []
    for aid in sorted({c.agent_id for c in convs if c.agent_id is not None}):
        group = [c for c in convs if c.agent_id == aid]
        group_ids = {c.id for c in group}
        agent_messages = [m for m in messages if m.conversation_id in group_ids]
        agent_feedback = [
            m for m in agent_messages if m.feedback in {"like", "dislike"}
        ]
        agent_likes = sum(m.feedback == "like" for m in agent_feedback)
        error_count = sum(m.status == "error" for m in agent_messages)
        agent_data.append(
            {
                "agent_id": aid,
                "agent_name": group[0].agent_name,
                "feedback_count": len(agent_feedback),
                "like_rate": _rate(agent_likes, len(agent_feedback)),
                "error_rate": _rate(error_count, sum(m.status != "cancelled" for m in agent_messages)),
                "needs_attention": (
                    len(agent_feedback) >= 5
                    and _rate(agent_likes, len(agent_feedback)) < 0.6
                )
                or _rate(error_count, sum(m.status != "cancelled" for m in agent_messages)) > 0.1,
            }
        )
    result = {
        "range": {"start_date": str(start), "end_date": str(end)},
        "overview": {
            "feedback_count": len(feedback),
            "like_rate": _rate(likes, len(feedback)),
            "dislike_rate": _rate(dislikes, len(feedback)),
            "annotated_conversation_count": len(annotated),
            "annotation_coverage": _rate(len(annotated), len(convs)),
            "error_rate": _rate(errors, len(messages)),
            "avg_latency_ms": int(sum(latency) / len(latency)) if latency else 0,
        },
        "daily": daily,
        "by_agent": agent_data,
        "top_tags": [
            {"tag": k, "count": v}
            for k, v in sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)[
                :20
            ]
        ],
        "recent_dislikes": recent_data,
    }
    return ResponseSchema(data=result)


@router.get("/{kind}/export")
async def analytics_export(
    kind: str,
    format: str = "csv",
    start_date: date | None = None,
    end_date: date | None = None,
    period: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    if format != "csv" or kind not in {"usage", "cost", "evaluation"}:
        return ResponseSchema(code=400, message="仅支持 usage、cost、evaluation CSV")
    import csv
    import io

    from fastapi.responses import StreamingResponse

    if kind == "usage":
        data = (await usage(start_date, end_date, period, None, None, db)).data
    elif kind == "cost":
        data = (await cost(start_date, end_date, period, None, None, db)).data
    else:
        data = (await evaluation(start_date, end_date, period, None, None, db)).data

    def generate():
        stream = io.StringIO()
        stream.write("\ufeff")
        writer = csv.writer(stream)
        writer.writerow(list(data["daily"][0].keys()) if data["daily"] else ["date"])
        for row in data["daily"]:
            writer.writerow([csv_safe(value) for value in row.values()])
            yield stream.getvalue()
            stream.seek(0)
            stream.truncate(0)

    return StreamingResponse(
        generate(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={kind}.csv"},
    )
