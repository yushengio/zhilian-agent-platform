"""变量迁移仅对隔离测试库实际升降级。"""

import pytest
from sqlalchemy import text

from src.core.config import get_settings
from src.infra.database import engine
from test.test_review_fixes_e_migration import _alembic


@pytest.mark.asyncio(loop_scope="session")
async def test_conversation_variables_roundtrip():
    assert get_settings().DB_NAME == "chenguang_test"
    await _alembic("upgrade", "head")
    try:
        await _alembic("downgrade", "e106c8d92a41")
        async with engine.connect() as db:
            assert not (
                await db.execute(
                    text("SHOW COLUMNS FROM conversations LIKE 'variables'")
                )
            ).all()
        await _alembic("upgrade", "head")
        async with engine.connect() as db:
            column = (
                await db.execute(
                    text("SHOW COLUMNS FROM conversations LIKE 'variables'")
                )
            ).one()
            assert column.Type == "json" and column.Null == "YES"
    finally:
        await _alembic("upgrade", "head")
