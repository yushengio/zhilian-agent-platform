"""费用统计、派生数据、预算与告警不得跨币种相加。"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.analytics.model import UsageDailyStat
from src.modules.analytics.service import rebuild_daily_stats
from src.modules.usage.model import LLMUsageLog
from test.test_security import add_user, token_for

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _logs(when=None):
    async with AsyncSessionLocal() as db:
        for currency, amount in (("CNY", "2"), ("USD", "1")):
            db.add(
                LLMUsageLog(
                    source="model_test",
                    kind="chat",
                    model_id=88,
                    model_name="same-model",
                    status="success",
                    currency=currency,
                    cost=Decimal(amount),
                    total_tokens=10,
                    **({"created_at": when} if when else {}),
                )
            )
        await db.commit()


async def test_reports_select_currency_without_losing_other_currency_totals(client):
    await _logs()
    user = await add_user("e-money", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    for report in ("usage", "cost"):
        for currency, expected in (("CNY", "2"), ("USD", "1")):
            response = (
                await client.get(
                    f"/api/v1/analytics/{report}?period=today&currency={currency}",
                    headers=headers,
                )
            ).json()
            assert response["code"] == 200
            data = response["data"]
            assert Decimal(data["overview"]["total_cost"]) == Decimal(expected)
            assert data["overview"]["currency"] == currency
            assert {
                k: Decimal(v) for k, v in data["overview"]["costs_by_currency"].items()
            } == {"CNY": Decimal(2), "USD": Decimal(1)}
            for group in (data["daily"], data["by_model"], data["by_agent"]):
                assert all(row["currency"] == currency for row in group)
            if report == "cost":
                assert data["budget"]["currency"] == "CNY"
                assert Decimal(data["budget"]["spent"]) == Decimal(2)
    export = await client.get(
        "/api/v1/analytics/cost/export?period=today&currency=USD", headers=headers
    )
    assert (
        export.status_code == 200 and "currency" in export.text and "USD" in export.text
    )
    dashboard = (await client.get("/api/v1/dashboard/stats", headers=headers)).json()[
        "data"
    ]
    assert Decimal(dashboard["today_cost"]) == Decimal(2)
    assert dashboard["currency"] == "CNY"
    assert Decimal(dashboard["costs_by_currency"]["USD"]) == Decimal(1)


async def test_daily_rebuild_preserves_currency_dimension_and_idempotence(client):
    yesterday = (datetime.now(timezone.utc) + timedelta(hours=8)).date() - timedelta(
        days=1
    )
    await _logs(datetime.combine(yesterday, datetime.min.time()) + timedelta(hours=4))
    async with AsyncSessionLocal() as db:
        await rebuild_daily_stats(yesterday, yesterday, db)
        await rebuild_daily_stats(yesterday, yesterday, db)
        rows = list((await db.scalars(select(UsageDailyStat))).all())
        assert len(rows) == 2
        assert {(r.currency, r.call_count, Decimal(r.cost)) for r in rows} == {
            ("CNY", 1, Decimal(2)),
            ("USD", 1, Decimal(1)),
        }
    user = await add_user("e-history", superuser=True)
    response = await client.get(
        f"/api/v1/analytics/cost?start_date={yesterday}&end_date={yesterday}&currency=USD",
        headers={"Authorization": "Bearer " + token_for(user)},
    )
    data = response.json()["data"]
    assert Decimal(data["overview"]["total_cost"]) == Decimal(1)


async def test_daily_cost_alert_is_explicitly_cny_and_excludes_usd(client):
    from src.modules.alert.model import AlertRule
    from src.modules.alert.service import calculate_metric, evaluate_alert_rules

    await _logs()
    async with AsyncSessionLocal() as db:
        rule = AlertRule(
            name="CNY budget",
            metric="cost_daily",
            operator="gt",
            threshold=Decimal("2.5"),
            window_minutes=1440,
            min_samples=10,
            severity="warning",
            enabled=True,
            cooldown_minutes=60,
        )
        db.add(rule)
        await db.commit()
        value, samples = await calculate_metric(db, rule)
        assert value == Decimal(2) and samples == 1
        await evaluate_alert_rules(db)
        from src.modules.alert.model import AlertEvent

        assert not list((await db.scalars(select(AlertEvent))).all())


async def test_unknown_legacy_currency_stays_separate_from_cny(client):
    await _logs()
    async with AsyncSessionLocal() as db:
        db.add(
            LLMUsageLog(
                source="model_test",
                kind="chat",
                model_name="legacy",
                status="success",
                currency="M tokens",
                cost=Decimal("999"),
            )
        )
        await db.commit()
    user = await add_user("e-legacy", superuser=True)
    response = await client.get(
        "/api/v1/analytics/cost?period=today",
        headers={"Authorization": "Bearer " + token_for(user)},
    )
    data = response.json()["data"]
    assert Decimal(data["overview"]["total_cost"]) == Decimal(2)
    assert Decimal(data["overview"]["costs_by_currency"]["UNKNOWN"]) == Decimal(999)
