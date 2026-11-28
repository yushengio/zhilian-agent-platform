import os

os.environ["DB_NAME"] = "chenguang_test"
os.environ["REDIS_DB"] = "15"
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret-key-0123456789abcdef0123456789abcdef0123456789abcd"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["ENCRYPTION_KEY"] = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
os.environ["DEEPSEEK_API_KEY"] = "test-deepseek-api-key"
os.environ["APP_DEBUG"] = "false"

import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.engine import URL

from src.core.base_model import Base
from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal, engine
from src.infra.redis_cache import _redis_client

import src.modules.user.model
import src.modules.permission.model
import src.modules.role.model
import src.modules.provider.model
import src.modules.model.model
import src.modules.prompt.model
import src.modules.knowledge.model
import src.modules.tool.model
import src.modules.agent.model
import src.modules.usage.model
import src.modules.conversation.model
import src.modules.analytics.model
import src.modules.api_key.model
import src.modules.audit.model
import src.modules.alert.model
import src.modules.system_settings.model


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def prepare_test_database():
    settings = get_settings()
    if settings.DB_NAME != "chenguang_test" or settings.REDIS_DB != 15:
        raise RuntimeError("测试数据库隔离配置错误")
    server_engine = create_async_engine(URL.create(
        "mysql+asyncmy",
        username=settings.DB_USER,
        password=settings.DB_PASSWORD,
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        query={"charset": "utf8mb4"},
    ))
    try:
        async with server_engine.begin() as connection:
            await connection.execute(text("CREATE DATABASE IF NOT EXISTS `chenguang_test` CHARACTER SET utf8mb4"))
    finally:
        await server_engine.dispose()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await _redis_client.ping()
    yield
    await engine.dispose()
    await _redis_client.aclose()


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def clean_test_data(prepare_test_database):
    yield
    async with engine.begin() as connection:
        await connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in reversed(Base.metadata.sorted_tables):
            await connection.execute(text(f"DELETE FROM `{table.name}`"))
        await connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    await _redis_client.flushdb()


@pytest_asyncio.fixture(loop_scope="session")
async def client():
    from httpx import ASGITransport, AsyncClient
    from src.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client
