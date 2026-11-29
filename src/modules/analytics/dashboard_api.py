from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import ResponseSchema
from src.core.config import get_settings
from src.core.deps import require_permission
from src.infra.database import get_db
from src.modules.agent.model import Agent
from src.modules.alert.model import AlertEvent
from src.modules.analytics.api import _usage
from src.modules.conversation.model import Message
from src.modules.knowledge.model import Document, KnowledgeBase, Segment
from src.modules.usage.model import LLMUsageLog

router = APIRouter(
    prefix="/dashboard",
    tags=["工作台"],
    dependencies=[Depends(require_permission("analytics:read"))],
)


@router.get("/stats")
async def stats(db: AsyncSession = Depends(get_db)):
    now_utc = datetime.now(timezone.utc)
    now = now_utc + timedelta(hours=8)
    today = now.date()
    current = await _usage(db, today, today)
    previous_start = datetime.combine(
        today - timedelta(days=1), datetime.min.time()
    ) - timedelta(hours=8)
    previous_end = now_utc.replace(tzinfo=None) - timedelta(days=1)
    previous_rows = (
        await db.scalars(
            select(LLMUsageLog).where(
                LLMUsageLog.created_at >= previous_start,
                LLMUsageLog.created_at < previous_end,
            )
        )
    ).all()
    previous_chat = [row for row in previous_rows if row.kind == "chat"]
    previous = {
        "overview": {
            "total_calls": len(previous_chat),
            "total_tokens": sum(row.total_tokens for row in previous_chat),
            "total_cost": str(
                sum(
                    (row.cost for row in previous_rows if row.currency == "CNY"),
                    start=0,
                )
            ),
        }
    }

    def trend(a, b):
        return round((a - b) / b, 4) if b else None

    total = await db.scalar(select(func.count(Agent.id))) or 0
    active = (
        await db.scalar(select(func.count(Agent.id)).where(Agent.status == "active"))
        or 0
    )
    a = current["overview"]
    b = previous["overview"]
    return ResponseSchema(
        data={
            "today_calls": a["total_calls"],
            "today_tokens": a["total_tokens"],
            "today_cost": a["total_cost"],
            "currency": "CNY",
            "costs_by_currency": a["costs_by_currency"],
            "today_calls_trend": trend(a["total_calls"], b["total_calls"]),
            "today_tokens_trend": trend(a["total_tokens"], b["total_tokens"]),
            "today_cost_trend": trend(float(a["total_cost"]), float(b["total_cost"])),
            "agent_count": total,
            "active_agent_count": active,
        }
    )


@router.get("/trends")
async def trends(
    days: int = Query(7, ge=1, le=366), db: AsyncSession = Depends(get_db)
):
    end = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    start = end - timedelta(days=days - 1)
    result = await _usage(db, start, end)
    return ResponseSchema(
        data=[
            {"date": x["date"], "calls": x["calls"], "tokens": x["tokens"]}
            for x in result["daily"]
        ]
    )


@router.get("/top-agents")
async def top_agents(
    limit: int = Query(5, ge=1, le=20), db: AsyncSession = Depends(get_db)
):
    end = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    data = await _usage(db, end - timedelta(days=6), end)
    return ResponseSchema(
        data=[
            {
                "agent_id": x["agent_id"],
                "agent_name": x["agent_name"],
                "calls": x["calls"],
                "success_rate": x["success_rate"],
                "avg_latency_ms": x["avg_latency_ms"],
            }
            for x in [item for item in data["by_agent"] if item["agent_id"]][:limit]
        ]
    )


@router.get("/recent-alerts")
async def recent_alerts(db: AsyncSession = Depends(get_db)):
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
    alerts = []
    failures = (
        await db.execute(
            select(
                LLMUsageLog.error_type, func.count(), func.max(LLMUsageLog.created_at)
            )
            .where(LLMUsageLog.created_at >= since, LLMUsageLog.status == "error")
            .group_by(LLMUsageLog.error_type)
        )
    ).all()
    for error, count, latest in failures:
        alerts.append(
            {
                "level": "error",
                "message": f"模型调用失败（{error or 'unknown'}）：{count} 次",
                "time": latest,
                "link": "/analytics",
            }
        )
    docs = (
        await db.scalars(
            select(Document)
            .where(Document.created_at >= since, Document.status == "failed")
            .order_by(Document.created_at.desc())
            .limit(10)
        )
    ).all()
    for d in docs:
        alerts.append(
            {
                "level": "error",
                "message": f"文档处理失败：{d.file_name}",
                "time": d.created_at,
                "link": f"/knowledge/{d.knowledge_base_id}",
            }
        )
    dislikes = (
        await db.scalars(
            select(Message)
            .where(Message.created_at >= since, Message.feedback == "dislike")
            .order_by(Message.created_at.desc())
            .limit(10)
        )
    ).all()
    for m in dislikes:
        alerts.append(
            {
                "level": "warning",
                "message": "收到一条点踩反馈",
                "time": m.created_at,
                "link": f"/conversations/{m.conversation_id}",
            }
        )
    unresolved = (
        await db.scalars(
            select(AlertEvent)
            .where(AlertEvent.status.in_(["firing", "acknowledged"]))
            .order_by(AlertEvent.created_at.desc(), AlertEvent.id.desc())
            .limit(20)
        )
    ).all()
    for event in unresolved:
        alerts.append(
            {
                "level": "error" if event.severity == "critical" else "warning",
                "message": event.message,
                "time": event.created_at,
                "link": "/system/alerts",
            }
        )
    return ResponseSchema(
        data=sorted(alerts, key=lambda x: x["time"], reverse=True)[:20]
    )


@router.get("/resource-usage")
async def resource_usage(db: AsyncSession = Depends(get_db)):
    kb = await db.scalar(select(func.count(KnowledgeBase.id))) or 0
    docs = await db.scalar(select(func.count(Document.id))) or 0
    segments = await db.scalar(select(func.count(Segment.id))) or 0
    storage = (
        await db.scalar(select(func.coalesce(func.sum(Document.file_size_bytes), 0)))
        or 0
    )
    now = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    month = now.replace(day=1)
    rows = await _usage(db, month, now)
    spend = float(rows["overview"]["total_cost"])
    from src.modules.system_settings.service import get_effective_values

    budget = float(
        (await get_effective_values(db)).get(
            "monthly_budget_cny", get_settings().MONTHLY_BUDGET_CNY
        )
    )
    return ResponseSchema(
        data=[
            {
                "name": "知识库",
                "used": kb,
                "unit": "个",
            },
            {
                "name": "文档",
                "used": docs,
                "unit": "个",
            },
            {
                "name": "分段",
                "used": segments,
                "unit": "个",
            },
            {
                "name": "MinIO 存储",
                "used": storage,
                "unit": "bytes",
            },
            {
                "name": "本月费用",
                "used": spend,
                "total": budget,
                "percentage": spend / budget * 100 if budget else 0,
                "unit": "CNY",
            },
        ]
    )
