import asyncio
import os
import shutil
import sys
import warnings
from pathlib import Path
from uuid import uuid4

os.environ["SETTINGS_ENV_FILE"] = "none"
os.environ["DB_NAME"] = "zhilian_test"
os.environ["REDIS_DB"] = "15"
os.environ["JWT_SECRET_KEY"] = (
    "test-jwt-secret-key-0123456789abcdef0123456789abcdef0123456789abcd"
)
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["ENCRYPTION_KEY"] = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
os.environ["DEEPSEEK_API_KEY"] = "test-deepseek-api-key"
os.environ["APP_DEBUG"] = "false"

import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine

from src.core.base_model import Base
from src.core.config import get_settings
from src.infra.database import engine
from src.infra.redis_cache import _redis_client
from src.modules.tool.datasources.model import ToolDatasource  # noqa: F401


def pytest_addoption(parser):
    parser.addoption("--live-token-budget", type=int, default=500, help="本次已授权的 live 总额度，默认500 token")


def pytest_configure(config):
    # 不复用其他 Windows 账户以 0700 权限创建的目录；显式 basetemp 仍按调用者配置。
    if config.option.basetemp:
        Path(config.option.basetemp).resolve().parent.mkdir(parents=True, exist_ok=True)
        return
    temporary_root = (config.rootpath / ".cache" / "pytest-runs").resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    run_directory = temporary_root / ("run-" + uuid4().hex)
    config.option.basetemp = str(run_directory)

    def cleanup_run_directory():
        # 只删除本次生成的目录，拒绝链接指向其他位置，不动其他用户的旧缓存。
        if run_directory.is_symlink() or run_directory.resolve().parent != temporary_root:
            warnings.warn("本次测试临时目录边界异常，已保留供检查", RuntimeWarning)
            return
        if not run_directory.exists():
            return
        try:
            shutil.rmtree(run_directory)
        except OSError:
            warnings.warn("本次测试临时目录未能清理，已保留；不影响测试退出码", RuntimeWarning)

    config.add_cleanup(cleanup_run_directory)


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def prepare_test_database():
    settings = get_settings()
    if settings.DB_NAME != "zhilian_test" or settings.REDIS_DB != 15:
        raise RuntimeError("测试数据库隔离配置错误")
    server_engine = create_async_engine(
        URL.create(
            "mysql+asyncmy",
            username=settings.DB_USER,
            password=settings.DB_PASSWORD,
            host=settings.DB_HOST,
            port=settings.DB_PORT,
            query={"charset": "utf8mb4"},
        )
    )
    try:
        async with server_engine.begin() as connection:
            await connection.execute(
                text(
                    "CREATE DATABASE IF NOT EXISTS `zhilian_test` CHARACTER SET utf8mb4"
                )
            )
    finally:
        await server_engine.dispose()
    # 空测试库先真实执行迁移，避免 create_all 先建表却没有版本记录。
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "alembic",
        "upgrade",
        "head",
        env={**os.environ, "SETTINGS_ENV_FILE": "none"},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, error = await asyncio.wait_for(process.communicate(), 120)
    except BaseException:
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise
    if process.returncode:
        raise RuntimeError("测试库迁移失败：" + error.decode(errors="replace"))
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


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def live_token_budget(request):
    limit = request.config.getoption("--live-token-budget")
    if limit <= 0:
        raise ValueError("live 额度必须大于0")
    return {"used": 0, "reserved": 0, "limit": limit}


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def enforce_live_token_budget(request, clean_test_data, live_token_budget, monkeypatch):
    """发送前保守预留预算，清理测试数据前再核对真实用量。"""
    is_live = request.node.get_closest_marker("live") is not None
    if is_live and live_token_budget["used"] >= live_token_budget["limit"]:
        import pytest

        pytest.fail("live 累计额度已耗尽，禁止继续发起真实调用")
    if is_live:
        from openai.resources.chat.completions import AsyncCompletions
        from openai.resources.embeddings import AsyncEmbeddings

        from test.live_budget import reserve_request

        chat_create = AsyncCompletions.create
        embedding_create = AsyncEmbeddings.create

        async def guarded_chat(client, *args, **kwargs):
            if not isinstance(kwargs.get("max_tokens"), int):
                raise RuntimeError("live 对话请求必须显式限制 max_tokens")
            reserve_request(live_token_budget, kwargs)
            return await chat_create(client, *args, **kwargs)

        async def guarded_embedding(client, *args, **kwargs):
            reserve_request(live_token_budget, kwargs)
            return await embedding_create(client, *args, **kwargs)

        monkeypatch.setattr(AsyncCompletions, "create", guarded_chat)
        monkeypatch.setattr(AsyncEmbeddings, "create", guarded_embedding)
    yield
    if not is_live:
        return
    from sqlalchemy import func, select

    from src.infra.database import AsyncSessionLocal
    from src.modules.usage.model import LLMUsageLog

    async with AsyncSessionLocal() as db:
        used = int(
            await db.scalar(select(func.coalesce(func.sum(LLMUsageLog.total_tokens), 0)))
            or 0
        )
    live_token_budget["used"] += used
    print(f"Live suite cumulative tokens: {live_token_budget['used']}/{live_token_budget['limit']}")
    assert live_token_budget["used"] <= live_token_budget["limit"]


@pytest_asyncio.fixture(loop_scope="session")
async def client():
    from httpx import ASGITransport, AsyncClient

    from src.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as test_client:
        yield test_client


@pytest_asyncio.fixture(autouse=True)
async def mock_public_dns(request, monkeypatch):
    """普通测试不依赖外部 DNS；IP 字面量仍执行真实内网拦截。"""
    if request.node.get_closest_marker("live") is None:
        from ipaddress import ip_address
        from unittest.mock import AsyncMock

        monkeypatch.setattr("src.core.url_utils._resolve_public_ips", AsyncMock(return_value=[ip_address("93.184.216.34")]))
