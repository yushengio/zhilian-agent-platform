"""数据源表迁移实际升降级。"""

import pytest
from sqlalchemy import text

from src.core.config import get_settings
from src.infra.database import engine
from test.test_review_fixes_e_migration import _alembic


@pytest.mark.asyncio(loop_scope="session")
async def test_datasource_revision_upgrade_downgrade():
    assert get_settings().DB_NAME == "chenguang_test"
    await _alembic("upgrade", "head")
    try:
        await _alembic("downgrade", "f111a01b2026")
        async with engine.connect() as db:
            assert not (
                await db.execute(text("SHOW TABLES LIKE 'tool_datasources'"))
            ).all()
        await _alembic("upgrade", "head")
        async with engine.connect() as db:
            rows = (
                (await db.execute(text("SHOW COLUMNS FROM tool_datasources")))
                .mappings()
                .all()
            )
            assert {r["Field"] for r in rows} >= {
                "name",
                "host",
                "port",
                "database",
                "username",
                "password",
                "status",
                "created_by",
            }
            assert next(r for r in rows if r["Field"] == "password")["Null"] == "NO"
    finally:
        await _alembic("upgrade", "head")
