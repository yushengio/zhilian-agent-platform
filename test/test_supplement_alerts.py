from decimal import Decimal

import pytest
from sqlalchemy import func, select

from src.infra.database import AsyncSessionLocal
from src.modules.agent.model import Agent
from src.modules.alert.api import test_rule as preview_rule
from src.modules.alert.model import AlertEvent, AlertRule
from src.modules.alert.service import calculate_metric, evaluate_alert_rules
from src.modules.knowledge.model import Document, KnowledgeBase
from src.modules.usage.model import LLMUsageLog


def make_rule(metric, **changes):
    values = dict(
        name="补充审查",
        metric=metric,
        operator="gt",
        threshold=Decimal("1"),
        window_minutes=30,
        min_samples=10,
        severity="warning",
        enabled=True,
        cooldown_minutes=60,
    )
    values.update(changes)
    return AlertRule(**values)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "metric, expected", [("cost_daily", True), ("error_rate", False)]
)
async def test_preview_and_evaluation_agree_below_min_samples(metric, expected):
    async with AsyncSessionLocal() as db:
        rule = make_rule(metric)
        db.add_all(
            [
                rule,
                LLMUsageLog(
                    source="model_test",
                    kind="chat",
                    model_name="fake",
                    status="error",
                    cost=Decimal("7"),
                ),
            ]
        )
        await db.commit()
        preview = (await preview_rule(rule.id, db)).data
        assert preview["samples"] == 1
        assert preview["would_fire"] is expected
        assert await db.scalar(select(func.count()).select_from(AlertEvent)) == 0
        await evaluate_alert_rules(db)
        assert await db.scalar(select(func.count()).select_from(AlertEvent)) == int(
            expected
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_document_failures_and_samples_only_include_agent_knowledge_bases():
    async with AsyncSessionLocal() as db:
        own, other = KnowledgeBase(name="关联知识库"), KnowledgeBase(name="其他知识库")
        db.add_all([own, other])
        await db.flush()
        agent = Agent(
            name="范围助手",
            type="conversation",
            config={"knowledge_base_ids": [own.id]},
        )
        empty = Agent(
            name="空范围助手", type="conversation", config={"knowledge_base_ids": []}
        )
        db.add_all(
            [
                agent,
                empty,
                Document(
                    knowledge_base_id=own.id,
                    file_name="failed.txt",
                    file_type="txt",
                    status="failed",
                ),
                Document(
                    knowledge_base_id=own.id,
                    file_name="ok.txt",
                    file_type="txt",
                    status="completed",
                ),
                Document(
                    knowledge_base_id=other.id,
                    file_name="other.txt",
                    file_type="txt",
                    status="failed",
                ),
            ]
        )
        await db.commit()
        rule = make_rule("document_failed", scope_agent_id=agent.id, min_samples=1)
        assert await calculate_metric(db, rule) == (Decimal("1"), 2)
        rule.scope_agent_id = empty.id
        assert await calculate_metric(db, rule) == (Decimal("0"), 0)
        rule.scope_agent_id = 99999999
        assert await calculate_metric(db, rule) == (Decimal("0"), 0)
        rule.scope_agent_id = None
        assert await calculate_metric(db, rule) == (Decimal("2"), 3)
