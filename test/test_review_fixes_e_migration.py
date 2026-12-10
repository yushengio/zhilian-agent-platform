"""只在测试库实际升级/降级，确认币种维度与历史派生数据兼容策略。"""

import asyncio
import os
import sys

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from src.core.config import get_settings
from src.infra.database import engine


async def _alembic(*args):
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "alembic",
        *args,
        env={**os.environ, "DB_NAME": "chenguang_test", "REDIS_DB": "15"},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, error = await asyncio.wait_for(process.communicate(), 45)
    except BaseException:
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise
    assert process.returncode == 0, error.decode(errors="replace")


@pytest.mark.asyncio(loop_scope="session")
async def test_currency_revision_upgrade_downgrade_preserves_derived_facts_and_raw_bills():
    assert get_settings().DB_NAME == "chenguang_test"
    # create_all不能给既有测试表补列；首次先显式升级，之后仍真实走降级/升级验证。
    async with engine.connect() as db:
        has_column = bool(
            (
                await db.execute(
                    text("SHOW COLUMNS FROM usage_daily_stats LIKE 'currency'")
                )
            ).all()
        )
    # CI首次create_all生成完整测试schema但没有Alembic marker；仅在隔离测试库
    # 根据已检查的列建立起点，不能让upgrade从base重复创建整库表。
    await _alembic("stamp", "head" if has_column else "c7f78fe3a102")
    await _alembic("upgrade", "head")
    async with engine.begin() as db:
        await db.execute(
            text(
                "INSERT INTO usage_daily_stats (stat_date, source, kind, agent_id, model_id, user_id, model_name, currency, call_count, success_count, error_count, prompt_tokens, completion_tokens, total_tokens, cost, latency_ms_sum, first_token_ms_sum, first_token_count) VALUES ('2026-11-01','migration','chat',0,0,0,'synthetic',:currency,1,1,0,10,0,10,:cost,0,0,0)"
            ),
            [{"currency": "CNY", "cost": "2"}, {"currency": "USD", "cost": "1"}],
        )
        await db.execute(
            text(
                "INSERT INTO llm_usage_logs (source,kind,model_name,status,currency,cost) VALUES ('migration','chat','synthetic','success','USD',1)"
            )
        )
    try:
        await _alembic("downgrade", "c7f78fe3a102")
        async with engine.connect() as db:
            rows = (
                await db.execute(text("SELECT call_count,cost FROM usage_daily_stats"))
            ).all()
            assert (
                len(rows) == 1
                and rows[0].call_count == 2
                and str(rows[0].cost) == "3.000000"
            )
        await _alembic("upgrade", "head")
        async with engine.connect() as db:
            row = (
                await db.execute(
                    text("SELECT currency,call_count,cost FROM usage_daily_stats")
                )
            ).one()
            assert (
                row.currency == "UNKNOWN"
                and row.call_count == 2
                and str(row.cost) == "3.000000"
            )
            raw = (
                await db.execute(text("SELECT currency,cost FROM llm_usage_logs"))
            ).one()
            assert raw.currency == "USD" and str(raw.cost) == "1.000000"
            assert (
                await db.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar_one() == ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    finally:
        await _alembic("upgrade", "head")
