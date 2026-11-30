from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.agent.model import Agent
from src.modules.alert.model import AlertEvent, AlertRule
from src.modules.conversation.model import Conversation, Message
from src.modules.knowledge.model import Document
from src.modules.usage.model import LLMUsageLog


async def calculate_metric(db: AsyncSession, rule: AlertRule):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if rule.metric == "cost_daily":
        start = (datetime.now(timezone.utc) + timedelta(hours=8)).date().isoformat()
        start_utc = datetime.fromisoformat(start) - timedelta(hours=8)
        q = select(func.coalesce(func.sum(LLMUsageLog.cost), 0), func.count()).where(
            LLMUsageLog.created_at >= start_utc,
            LLMUsageLog.created_at < start_utc + timedelta(days=1),
            LLMUsageLog.currency == "CNY",
        )
        if rule.scope_agent_id is not None:
            q = q.where(LLMUsageLog.agent_id == rule.scope_agent_id)
        value, samples = (await db.execute(q)).one()
        return Decimal(str(value)), int(samples)
    since = now - timedelta(minutes=rule.window_minutes)
    if rule.metric in {"error_rate", "avg_latency_ms"}:
        q = select(
            func.count(),
            func.sum(case((LLMUsageLog.status == "error", 1), else_=0)),
            func.avg(LLMUsageLog.latency_ms),
        ).where(
            LLMUsageLog.created_at >= since,
            LLMUsageLog.kind == "chat",
            LLMUsageLog.status != "cancelled",
        )
        if rule.scope_agent_id is not None:
            q = q.where(LLMUsageLog.agent_id == rule.scope_agent_id)
        count, errors, latency = (await db.execute(q)).one()
        if rule.metric == "error_rate":
            return Decimal(int(errors or 0)) / Decimal(count or 1) * 100, int(
                count or 0
            )
        return Decimal(str(latency or 0)), int(count or 0)
    if rule.metric == "dislike_rate":
        q = (
            select(
                func.count(),
                func.sum(case((Message.feedback == "dislike", 1), else_=0)),
            )
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Message.created_at >= since, Message.role == "assistant")
        )
        if rule.scope_agent_id is not None:
            q = q.where(Conversation.agent_id == rule.scope_agent_id)
        count, dislikes = (await db.execute(q)).one()
        return Decimal(int(dislikes or 0)) / Decimal(count or 1) * 100, int(count or 0)
    if rule.metric == "document_failed":
        knowledge_base_ids = None
        if rule.scope_agent_id is not None:
            agent = await db.get(Agent, rule.scope_agent_id)
            config = agent.config if agent and isinstance(agent.config, dict) else {}
            raw_ids = config.get("knowledge_base_ids", [])
            knowledge_base_ids = (
                [item for item in raw_ids if isinstance(item, int) and item > 0]
                if isinstance(raw_ids, list)
                else []
            )
            if not knowledge_base_ids:
                return Decimal(0), 0
        q = (
            select(func.count())
            .select_from(Document)
            .where(Document.updated_at >= since, Document.status == "failed")
        )
        samples_q = (
            select(func.count())
            .select_from(Document)
            .where(Document.updated_at >= since)
        )
        if knowledge_base_ids is not None:
            q = q.where(Document.knowledge_base_id.in_(knowledge_base_ids))
            samples_q = samples_q.where(
                Document.knowledge_base_id.in_(knowledge_base_ids)
            )
        return Decimal(await db.scalar(q) or 0), int(await db.scalar(samples_q) or 0)
    return Decimal(0), 0


def _matches(rule: AlertRule, value: Decimal) -> bool:
    return {
        "gt": value > rule.threshold,
        "gte": value >= rule.threshold,
        "lt": value < rule.threshold,
        "lte": value <= rule.threshold,
    }[rule.operator]


def has_enough_samples(rule: AlertRule, samples: int) -> bool:
    return rule.metric == "cost_daily" or samples >= rule.min_samples


async def evaluate_alert_rules(db: AsyncSession):
    rules = (
        await db.scalars(select(AlertRule).where(AlertRule.enabled.is_(True)))
    ).all()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for rule in rules:
        value, samples = await calculate_metric(db, rule)
        active = await db.scalar(
            select(AlertEvent.id)
            .where(
                AlertEvent.rule_id == rule.id,
                AlertEvent.status.in_(["firing", "acknowledged"]),
            )
            .limit(1)
        )
        if not has_enough_samples(rule, samples):
            continue
        matches = _matches(rule, value)
        if matches and not active:
            recent = await db.scalar(
                select(AlertEvent.id)
                .where(
                    AlertEvent.rule_id == rule.id,
                    AlertEvent.created_at
                    >= now - timedelta(minutes=rule.cooldown_minutes),
                )
                .limit(1)
            )
            if not recent:
                db.add(
                    AlertEvent(
                        rule_id=rule.id,
                        rule_name=rule.name,
                        severity=rule.severity,
                        metric_value=value,
                        threshold=rule.threshold,
                        message=f"{rule.name}：当前值 {value}，阈值 {rule.threshold}"
                        + (" CNY" if rule.metric == "cost_daily" else ""),
                        status="firing",
                    )
                )
        elif not matches and active:
            events = await db.scalars(
                select(AlertEvent).where(
                    AlertEvent.rule_id == rule.id,
                    AlertEvent.status.in_(["firing", "acknowledged"]),
                )
            )
            for event in events:
                event.status = "resolved"
                event.resolved_at = now
    await db.commit()
