"""定时重建只能在完整来源证据存在时覆盖迁移UNKNOWN历史。"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.analytics.model import UsageDailyStat
from src.modules.analytics.service import refresh_daily_stats
from src.modules.usage.model import LLMUsageLog


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("raw_count", [0, 1, 2])
async def test_periodic_rebuild_preserves_unknown_history_until_source_is_complete(
    raw_count,
):
    day = (datetime.now(timezone.utc) + timedelta(hours=8)).date() - timedelta(days=1)
    async with AsyncSessionLocal() as db:
        db.add(
            UsageDailyStat(
                stat_date=day,
                source="legacy",
                kind="chat",
                model_name="same",
                currency="UNKNOWN",
                call_count=2,
                success_count=2,
                total_tokens=20,
                prompt_tokens=20,
                cost=Decimal(3),
                latency_ms_sum=200,
            )
        )
        for currency, amount in [("CNY", "2"), ("USD", "1")][:raw_count]:
            db.add(
                LLMUsageLog(
                    source="legacy",
                    kind="chat",
                    model_name="same",
                    currency=currency,
                    status="success",
                    total_tokens=10,
                    prompt_tokens=10,
                    cost=Decimal(amount),
                    latency_ms=100,
                    created_at=datetime.combine(day, datetime.min.time())
                    + timedelta(hours=4),
                )
            )
        await db.commit()
    await refresh_daily_stats()
    async with AsyncSessionLocal() as db:
        rows = list(
            (
                await db.scalars(
                    select(UsageDailyStat).where(UsageDailyStat.stat_date == day)
                )
            ).all()
        )
        if raw_count < 2:
            assert len(rows) == 1 and rows[0].currency == "UNKNOWN"
            assert rows[0].call_count == 2 and rows[0].cost == Decimal(3)
        else:
            assert {(row.currency, row.cost, row.call_count) for row in rows} == {
                ("CNY", Decimal(2), 1),
                ("USD", Decimal(1), 1),
            }
