import asyncio
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select


def test_date_range_uses_shanghai_calendar_days_and_limits_366_days():
    from src.modules.conversation.api import _date_range

    start, end, utc_start, utc_end = _date_range(
        date(2026, 11, 1), date(2026, 11, 2), None
    )
    assert (start, end) == (date(2026, 11, 1), date(2026, 11, 2))
    assert utc_start == datetime(2026, 10, 31, 16)
    assert utc_end == datetime(2026, 11, 2, 16)
    with pytest.raises(Exception):
        _date_range(date(2025, 1, 1), date(2026, 1, 2), None)


@pytest.mark.asyncio(loop_scope="session")
async def test_rebuild_daily_stats_is_idempotent_and_converts_utc_midnight_boundary():
    from src.infra.database import AsyncSessionLocal
    from src.modules.analytics.model import UsageDailyStat
    from src.modules.analytics.service import rebuild_daily_stats
    from src.modules.usage.model import LLMUsageLog

    async with AsyncSessionLocal() as db:
        db.add_all(
            [
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_name="test",
                    status="success",
                    cost=Decimal("0.1"),
                    created_at=datetime(2026, 11, 1, 15, 59),
                    prompt_tokens=10,
                    completion_tokens=2,
                    total_tokens=12,
                    latency_ms=100,
                ),
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_name="test",
                    status="error",
                    cost=Decimal("0.2"),
                    created_at=datetime(2026, 11, 1, 16, 1),
                    prompt_tokens=20,
                    completion_tokens=3,
                    total_tokens=23,
                    latency_ms=200,
                ),
            ]
        )
        await db.commit()
        await rebuild_daily_stats(date(2026, 11, 1), date(2026, 11, 2), db)
        first = list(
            (
                await db.scalars(
                    select(UsageDailyStat).where(
                        UsageDailyStat.stat_date.in_(
                            [date(2026, 11, 1), date(2026, 11, 2)]
                        )
                    )
                )
            ).all()
        )
        await rebuild_daily_stats(date(2026, 11, 1), date(2026, 11, 2), db)
        second = list(
            (
                await db.scalars(
                    select(UsageDailyStat).where(
                        UsageDailyStat.stat_date.in_(
                            [date(2026, 11, 1), date(2026, 11, 2)]
                        )
                    )
                )
            ).all()
        )
        assert [(r.stat_date, r.call_count, r.total_tokens) for r in first] == [
            (date(2026, 11, 1), 1, 12),
            (date(2026, 11, 2), 1, 23),
        ]
        assert len(second) == 2 and sum(r.call_count for r in second) == 2


@pytest.mark.asyncio(loop_scope="session")
async def test_usage_endpoint_returns_zero_filled_dates_and_filters_agent(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.usage.model import LLMUsageLog
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    async with AsyncSessionLocal() as db:
        user = User(
            username="analytics-admin",
            email="analytics@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="analytics-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        db.add(
            LLMUsageLog(
                source="agent_debug",
                kind="chat",
                user_id=user.id,
                agent_id=agent.id,
                model_id=77,
                model_name="test",
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
                cost=Decimal("0.012345"),
                latency_ms=200,
                first_token_ms=40,
                status="success",
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        await db.commit()
        token = encode_jwt({"sub": str(user.id)})
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    response = await client.get(
        "/api/v1/analytics/usage",
        params={
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "agent_id": agent.id,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["daily"]) == 1 and data["daily"][0]["date"] == today.isoformat()
    assert (
        data["overview"]["total_calls"] == 1 and data["overview"]["total_tokens"] == 15
    )


@pytest.mark.slow
@pytest.mark.asyncio(loop_scope="session")
async def test_30_day_usage_query_stays_under_500ms(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.analytics.service import rebuild_daily_stats
    from src.modules.usage.model import LLMUsageLog
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        user = User(
            username="analytics-perf",
            email="analytics-perf@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="analytics-perf-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add_all(
            [
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    user_id=user.id,
                    agent_id=agent.id,
                    model_id=11,
                    model_name="perf",
                    prompt_tokens=300,
                    completion_tokens=50,
                    total_tokens=350,
                    cost=Decimal("0.0001"),
                    latency_ms=120,
                    status="success",
                    created_at=now - timedelta(days=index % 30),
                )
                for index in range(300)
            ]
        )
        await db.commit()
        token = encode_jwt({"sub": str(user.id)})
        await rebuild_daily_stats(today - timedelta(days=30), today, db)
    started = time.perf_counter()
    response = await client.get(
        "/api/v1/analytics/usage",
        params={"period": "30d"},
        headers={"Authorization": f"Bearer {token}"},
    )
    elapsed = (time.perf_counter() - started) * 1000
    assert (
        response.status_code == 200
        and response.json()["data"]["overview"]["total_calls"] == 300
    )
    assert elapsed < 500, f"30 日用量统计耗时 {elapsed:.1f}ms"


@pytest.mark.asyncio(loop_scope="session")
async def test_dashboard_endpoints_return_real_metrics(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.conversation.model import Conversation, Message
    from src.modules.usage.model import LLMUsageLog
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    async with AsyncSessionLocal() as db:
        user = User(
            username="dashboard-admin",
            email="dashboard-admin@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(
            name="dashboard-agent", type="conversation", status="active", config={}
        )
        db.add_all([user, agent])
        await db.flush()
        conversation = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=user.id,
            source="debug",
            title="dashboard",
            status="completed",
            tags=[],
        )
        db.add(conversation)
        await db.flush()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add_all(
            [
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content="ok",
                    status="success",
                    latency_ms=120,
                    created_at=now,
                ),
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    user_id=user.id,
                    agent_id=agent.id,
                    model_id=33,
                    model_name="dashboard-model",
                    prompt_tokens=20,
                    completion_tokens=5,
                    total_tokens=25,
                    cost=Decimal("0.01"),
                    latency_ms=120,
                    status="success",
                    created_at=now,
                ),
            ]
        )
        await db.commit()
        token = encode_jwt({"sub": str(user.id)})
    headers = {"Authorization": f"Bearer {token}"}
    responses = await asyncio.gather(
        client.get("/api/v1/dashboard/stats", headers=headers),
        client.get("/api/v1/dashboard/trends?days=7", headers=headers),
        client.get("/api/v1/dashboard/top-agents?limit=5", headers=headers),
        client.get("/api/v1/dashboard/recent-alerts", headers=headers),
        client.get("/api/v1/dashboard/resource-usage", headers=headers),
    )
    assert all(response.status_code == 200 for response in responses)
    stats, trends, agents, alerts, resources = [
        response.json()["data"] for response in responses
    ]
    assert (
        stats["agent_count"] == 1
        and stats["active_agent_count"] == 1
        and stats["today_calls"] == 1
        and stats["today_tokens"] == 25
    )
    assert len(trends) == 7 and trends[-1]["calls"] == 1
    assert (
        agents[0]["agent_name"] == "dashboard-agent"
        and agents[0]["avg_latency_ms"] == 120
    )
    assert isinstance(alerts, list) and {item["name"] for item in resources} >= {
        "知识库",
        "文档",
        "分段",
        "MinIO 存储",
        "本月费用",
    }
