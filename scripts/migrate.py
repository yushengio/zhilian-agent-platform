import asyncio

from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from src.core.config import get_settings


async def migrate(timeout=120, runner=None):
    """连接级锁覆盖整个迁移命令；锁等待失败时绝不开始DDL。"""
    engine = create_async_engine(get_settings().DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            locked = await connection.scalar(
                text("SELECT GET_LOCK('chenguang_migrate', :timeout)"),
                {"timeout": timeout},
            )
            await connection.commit()
            if locked != 1:
                raise RuntimeError("等待数据库迁移锁超时")
            try:
                await asyncio.to_thread(
                    runner or (lambda: command.upgrade(Config("alembic.ini"), "head"))
                )
            finally:
                await connection.execute(
                    text("SELECT RELEASE_LOCK('chenguang_migrate')")
                )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(migrate())
