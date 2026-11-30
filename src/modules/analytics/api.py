import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import partial

from fastapi import APIRouter, Depends
from sqlalchemy import String, and_, case, column, func, or_, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.base_schema import ResponseSchema
from src.core.config import get_settings
from src.core.csv_utils import csv_safe
from src.core.deps import require_permission
from src.infra.database import get_db
from src.modules.agent.model import Agent
from src.modules.analytics.service import aggregate_range, normalize_record
from src.modules.conversation.model import Conversation, Message
from src.modules.usage.model import LLMUsageLog
from src.modules.usage.money import SUPPORTED_CURRENCIES, costs_by_currency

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


def _sum_amount(records, key, *, kind=None, currency="CNY"):
    return sum(
        (
            Decimal(str(r[key] or 0))
            for r in records
            if (kind is None or r["kind"] == kind)
            and (key != "cost" or r["currency"] == currency)
        ),
        Decimal(0),
    )


def _rate(part, total):
    return round(float(part) / float(total), 4) if total else 0.0


def _money(records, currency):
    return {"currency": currency, "costs_by_currency": costs_by_currency(records)}


async def _usage(db, start, end, agent_id=None, model_id=None, currency="CNY"):
    _sum = partial(_sum_amount, currency=currency)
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
                **_money(records, currency),
                "avg_latency_ms": int(_sum(chat, "latency_ms_sum") / calls)
                if calls
                else 0,
                "success_rate": _rate(
                    sum(r["success_count"] for r in chat),
                    sum(r["success_count"] + r["error_count"] for r in chat),
                ),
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
            "agent_name": agent_names.get(aid, "已删除 Agent")
            if aid
            else "非 Agent 调用（模型测试、向量化）",
            "calls": sum(x["call_count"] for x in group if x["kind"] == "chat"),
            "tokens": int(
                _sum([x for x in group if x["kind"] == "chat"], "total_tokens")
            ),
            "cost": str(_sum(group, "cost")),
            **_money(group, currency),
            "success_rate": _rate(
                sum(x["success_count"] for x in group if x["kind"] == "chat"),
                sum(
                    x["success_count"] + x["error_count"]
                    for x in group
                    if x["kind"] == "chat"
                ),
            ),
            "avg_latency_ms": int(
                _sum([x for x in group if x["kind"] == "chat"], "latency_ms_sum")
                / max(1, sum(x["call_count"] for x in group if x["kind"] == "chat"))
            ),
        }
        for aid, group in agent_groups.items()
    ]
    by_agent.sort(key=lambda x: (not bool(x["agent_id"]), -x["calls"]))
    by_model = [
        {
            "model_id": mid or None,
            "model_name": f"{name}（向量化）"
            if not mid and any(x["kind"] == "embedding" for x in group)
            else name,
            "calls": sum(x["call_count"] for x in group if x["kind"] == "chat"),
            "tokens": int(
                _sum([x for x in group if x["kind"] == "chat"], "total_tokens")
            ),
            "cost": str(_sum(group, "cost")),
            **_money(group, currency),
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
            **_money(group, currency),
        }
        for source, group in source_groups.items()
    ]
    overview = {
        "total_calls": calls,
        "cancelled_count": sum(r["cancelled_count"] for r in chats),
        "total_tokens": prompt + completion,
        "total_cost": str(_sum(rows, "cost")),
        **_money(rows, currency),
        "avg_latency_ms": int(_sum(chats, "latency_ms_sum") / calls) if calls else 0,
        "avg_first_token_ms": int(_sum(chats, "first_token_ms_sum") / first_count)
        if first_count
        else 0,
        "success_rate": _rate(
            sum(r["success_count"] for r in chats),
            sum(r["success_count"] + r["error_count"] for r in chats),
        ),
        "conversation_count": conversation_count,
        "active_user_count": active_users,
    }
    return {
        "range": {"start_date": str(start), "end_date": str(end)},
        **_money(rows, currency),
        "overview": overview,
        "daily": daily,
        "by_agent": [x for x in by_agent if x["agent_id"]][:20]
        + [x for x in by_agent if not x["agent_id"]],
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
    currency: str = "CNY",
):
    if currency not in SUPPORTED_CURRENCIES | {"UNKNOWN"}:
        return ResponseSchema(code=400, message="不支持的费用币种")
    try:
        start, end = _range(start_date, end_date, period)
    except ValueError as exc:
        return ResponseSchema(code=400, message=str(exc))
    result = await _usage(db, start, end, agent_id, model_id, currency)
    days = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    previous = await _usage(db, prev_start, prev_end, agent_id, model_id, currency)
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
    currency: str = "CNY",
):
    if currency not in SUPPORTED_CURRENCIES | {"UNKNOWN"}:
        return ResponseSchema(code=400, message="不支持的费用币种")
    _sum = partial(_sum_amount, currency=currency)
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
            {
                "date": str(day),
                "chat": str(c),
                "embedding": str(e),
                "total": str(c + e),
                **_money(items, currency),
            }
        )
    model_data = [
        {
            "model_name": f"{name}（向量化）"
            if any(x["kind"] == "embedding" for x in g)
            else name,
            "cost": str(_sum(g, "cost")),
            **_money(g, currency),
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
    agents = (await _usage(db, start, end, agent_id, model_id, currency))["by_agent"]
    result = {
        "range": {"start_date": str(start), "end_date": str(end)},
        **_money(rows, currency),
        "overview": {
            **_money(rows, currency),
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
                "currency": currency,
                "costs_by_currency": x["costs_by_currency"],
                "percentage": _rate(float(x["cost"]), float(total)),
            }
            for x in agents
        ],
        "forecast": {
            **_money(month_rows, currency),
            "month_to_date": str(mtd),
            "projected_month": str(mtd * days_in_month / max(1, now.day)),
            "method": "按本月日均费用线性外推",
        },
        "budget": {
            "currency": "CNY",
            "spent": str(_sum_amount(month_rows, "cost", currency="CNY")),
            "monthly_budget": str(budget),
            "used_ratio": float(
                _sum_amount(month_rows, "cost", currency="CNY") / budget
            )
            if budget
            else 0,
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
    conversations = select(Conversation.id).correlate(None)
    if agent_id is not None:
        conversations = conversations.where(Conversation.agent_id == agent_id)
    # 标注和标签属于会话，仍按会话创建日统计，保留没有助手回复的会话。
    base = conversations.where(
        Conversation.created_at >= utc_start, Conversation.created_at < utc_end
    )
    conditions = [
        Message.conversation_id.in_(conversations),
        Message.role == "assistant",
        Message.created_at >= utc_start,
        Message.created_at < utc_end,
    ]
    if model_id is not None:
        matched_conversations = select(LLMUsageLog.conversation_id).where(
            LLMUsageLog.model_id == model_id,
            LLMUsageLog.kind == "chat",
            LLMUsageLog.conversation_id.is_not(None),
            LLMUsageLog.created_at >= utc_start,
            LLMUsageLog.created_at < utc_end,
        )
        base = base.where(Conversation.id.in_(matched_conversations))
        user_message = aliased(Message)
        linked_user = (
            select(user_message.id)
            .where(
                user_message.conversation_id == Message.conversation_id,
                user_message.role == "user",
                user_message.id == LLMUsageLog.message_id,
            )
            .correlate(Message, LLMUsageLog)
            .exists()
        )
        direct_usage = aliased(LLMUsageLog)
        has_direct_link = (
            select(direct_usage.id)
            .where(
                direct_usage.conversation_id == Message.conversation_id,
                direct_usage.message_id == Message.id,
                direct_usage.kind == "chat",
            )
            .correlate(Message)
            .exists()
        )
        # 优先确切回复关联；历史提问/空关联只能按持久化模型名回退，不推断并发轮次顺序。
        matched_usage = (
            select(LLMUsageLog.id)
            .where(
                LLMUsageLog.conversation_id == Message.conversation_id,
                LLMUsageLog.kind == "chat",
                LLMUsageLog.model_id == model_id,
                or_(
                    LLMUsageLog.message_id == Message.id,
                    and_(
                        ~has_direct_link,
                        or_(LLMUsageLog.message_id.is_(None), linked_user),
                        LLMUsageLog.model_name == Message.model_name,
                    ),
                ),
            )
            .correlate(Message)
            .exists()
        )
        conditions.append(matched_usage)
    # 内容只在最近10条点踩中以SQL LEFT读取，其他统计全部留在数据库完成。

    def count_if(condition):
        return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)

    summary = (
        (
            await db.execute(
                select(
                    func.count(Message.id).label("messages"),
                    count_if(Message.feedback == "like").label("likes"),
                    count_if(Message.feedback == "dislike").label("dislikes"),
                    count_if(Message.status == "error").label("errors"),
                    count_if(Message.status != "cancelled").label("finished"),
                    func.coalesce(
                        func.avg(func.nullif(Message.latency_ms, 0)), 0
                    ).label("latency"),
                ).where(*conditions)
            )
        )
        .mappings()
        .one()
    )
    conv_count, annotated = (
        await db.execute(
            select(
                func.count(Conversation.id),
                count_if(Conversation.satisfaction.is_not(None)),
            ).where(Conversation.id.in_(base))
        )
    ).one()
    feedback_count = summary["likes"] + summary["dislikes"]
    local_day = func.date(func.date_add(Message.created_at, text("INTERVAL 8 HOUR")))
    grouped = (
        (
            await db.execute(
                select(
                    local_day.label("day"),
                    count_if(Message.feedback == "like").label("likes"),
                    count_if(Message.feedback == "dislike").label("dislikes"),
                )
                .where(*conditions, Message.feedback.in_(["like", "dislike"]))
                .group_by(local_day)
            )
        )
        .mappings()
        .all()
    )
    days = {row["day"]: row for row in grouped}
    daily = []
    for day in _zeros(start, end):
        row = days.get(day, {"likes": 0, "dislikes": 0})
        daily.append(
            {
                "date": str(day),
                "likes": row["likes"],
                "dislikes": row["dislikes"],
                "like_rate": _rate(row["likes"], row["likes"] + row["dislikes"]),
            }
        )
    recent_data = [
        dict(row)
        for row in (
            await db.execute(
                select(
                    Message.id.label("message_id"),
                    Message.conversation_id,
                    Conversation.agent_name,
                    Message.feedback_comment.label("comment"),
                    func.left(Message.content, 100).label("content_preview"),
                    Message.created_at,
                )
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(*conditions, Message.feedback == "dislike")
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(10)
            )
        ).mappings()
    ]
    agents = (
        (
            await db.execute(
                select(
                    Conversation.agent_id,
                    func.max(Conversation.agent_name).label("name"),
                    count_if(Message.feedback == "like").label("likes"),
                    count_if(Message.feedback == "dislike").label("dislikes"),
                    count_if(Message.status == "error").label("errors"),
                    count_if(Message.status != "cancelled").label("finished"),
                )
                .outerjoin(
                    Message,
                    and_(
                        Conversation.id == Message.conversation_id,
                        *conditions,
                    ),
                )
                .where(
                    or_(
                        Conversation.id.in_(base),
                        Conversation.id.in_(
                            select(Message.conversation_id)
                            .where(*conditions)
                            .correlate(None)
                        ),
                    ),
                    Conversation.agent_id.is_not(None),
                )
                .group_by(Conversation.agent_id)
                .order_by(Conversation.agent_id)
            )
        )
        .mappings()
        .all()
    )
    agent_data = []
    for row in agents:
        feedback = row["likes"] + row["dislikes"]
        like_rate = _rate(row["likes"], feedback)
        error_rate = _rate(row["errors"], row["finished"])
        agent_data.append(
            {
                "agent_id": row["agent_id"],
                "agent_name": row["name"],
                "feedback_count": feedback,
                "like_rate": like_rate,
                "error_rate": error_rate,
                "needs_attention": (feedback >= 5 and like_rate < 0.6)
                or error_rate > 0.1,
            }
        )
    tags = (
        func.json_table(
            Conversation.tags, text("'$[*]' COLUMNS (tag VARCHAR(255) PATH '$')")
        )
        .table_valued(column("tag", String))
        .alias("tags")
    )
    distinct_tags = (
        select(Conversation.id, tags.c.tag)
        .select_from(Conversation)
        .join(tags, true())
        .where(Conversation.id.in_(base))
        .distinct()
        .subquery()
    )
    top_tags = [
        {"tag": tag, "count": count}
        for tag, count in (
            await db.execute(
                select(distinct_tags.c.tag, func.count().label("count"))
                .group_by(distinct_tags.c.tag)
                .order_by(func.count().desc(), distinct_tags.c.tag)
                .limit(20)
            )
        ).all()
    ]
    result = {
        "range": {"start_date": str(start), "end_date": str(end)},
        "overview": {
            "feedback_count": feedback_count,
            "like_rate": _rate(summary["likes"], feedback_count),
            "dislike_rate": _rate(summary["dislikes"], feedback_count),
            "annotated_conversation_count": annotated,
            "annotation_coverage": _rate(annotated, conv_count),
            "error_rate": _rate(summary["errors"], summary["finished"]),
            "avg_latency_ms": int(summary["latency"]),
        },
        "daily": daily,
        "by_agent": agent_data,
        "top_tags": top_tags,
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
    agent_id: int | None = None,
    model_id: int | None = None,
    db: AsyncSession = Depends(get_db),
    currency: str = "CNY",
):
    if format != "csv" or kind not in {"usage", "cost", "evaluation"}:
        return ResponseSchema(code=400, message="仅支持 usage、cost、evaluation CSV")
    import csv
    import io

    from fastapi.responses import StreamingResponse

    if kind == "usage":
        report = await usage(
            start_date, end_date, period, agent_id, model_id, db, currency
        )
    elif kind == "cost":
        report = await cost(
            start_date, end_date, period, agent_id, model_id, db, currency
        )
    else:
        report = await evaluation(start_date, end_date, period, agent_id, model_id, db)
    if report.code != 200:
        return report
    data = report.data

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
