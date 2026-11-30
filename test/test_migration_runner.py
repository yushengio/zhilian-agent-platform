import asyncio
import os
import sys

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from src.infra.database import engine
from src.main import app  # noqa: F401


@pytest.mark.asyncio(loop_scope="session")
async def test_alembic_stamp_persists_after_connection_closes():
    """获取迁移锁不能留下外部事务，导致版本标记在连接关闭时被回滚。"""
    expected_head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    async with engine.begin() as db:
        await db.execute(
            text(
                "CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
            )
        )
        original = (
            (await db.execute(text("SELECT version_num FROM alembic_version")))
            .scalars()
            .all()
        )
        await db.execute(text("DELETE FROM alembic_version"))
        await db.execute(text("INSERT INTO alembic_version VALUES ('a9e4d9176b21')"))
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "alembic",
            "stamp",
            "head",
            env={**os.environ, "DB_NAME": "chenguang_test"},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            await asyncio.wait_for(process.communicate(), timeout=30)
        except TimeoutError:
            # 锁等待可能更久；超时后必须结束子进程，避免清理后又改写版本表。
            if process.returncode is None:
                process.kill()
            await process.wait()
            raise
        assert process.returncode == 0
        async with engine.connect() as db:
            assert (
                await db.execute(text("SELECT version_num FROM alembic_version"))
            ).scalars().all() == [expected_head]
    finally:
        async with engine.begin() as db:
            await db.execute(text("DELETE FROM alembic_version"))
            for revision in original:
                await db.execute(
                    text("INSERT INTO alembic_version VALUES (:revision)"),
                    {"revision": revision},
                )
