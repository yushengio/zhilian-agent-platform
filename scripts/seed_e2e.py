import asyncio
import importlib
import os
import subprocess
import sys

if os.environ.get("APP_ENV", "").lower() == "prod":
    raise RuntimeError("E2E 不得在 prod 环境运行")
os.environ.update(
    DB_NAME="chenguang_test",
    REDIS_DB="15",
    APP_ENV="test",
    APP_DEBUG="false",
    LLM_FAKE_MODE="true",
    JWT_SECRET_KEY="test-e2e-secret-key-0123456789abcdef0123456789abcdef",
)


async def main() -> None:
    from sqlalchemy import text
    from sqlalchemy.engine import URL
    from sqlalchemy.ext.asyncio import create_async_engine

    from src.core.config import get_settings

    settings = get_settings()
    if settings.DB_NAME != "chenguang_test" or settings.REDIS_DB != 15:
        raise RuntimeError("E2E 初始化只允许使用 chenguang_test 和 Redis DB 15")
    if not settings.LLM_FAKE_MODE or settings.APP_ENV == "prod":
        raise RuntimeError("E2E 初始化必须启用 LLM_FAKE_MODE 且不能使用 prod 环境")
    if not os.getenv("E2E_ADMIN_PASSWORD"):
        raise RuntimeError("请设置 E2E_ADMIN_PASSWORD")
    settings.ADMIN_PASSWORD = os.environ["E2E_ADMIN_PASSWORD"]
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
            await connection.execute(text("DROP DATABASE IF EXISTS `chenguang_test`"))
            await connection.execute(
                text("CREATE DATABASE `chenguang_test` CHARACTER SET utf8mb4")
            )
    finally:
        await server_engine.dispose()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    from scripts.seed_admin import seed_admin
    from scripts.seed_demo import (
        seed_alert_rules,
        seed_demo,
    )
    from src.infra.minio_client import ensure_bucket_exists
    from src.infra.redis_cache import get_redis_client

    importlib.import_module("src.modules.api_key.model")
    await seed_admin()
    await asyncio.to_thread(ensure_bucket_exists)
    await seed_demo()
    await seed_alert_rules()
    redis = await get_redis_client()
    await redis.set("captcha:e2e-known", "E2E7", ex=300)
    print("E2E 管理员、模型与验证码已准备；数据库隔离为 chenguang_test / Redis DB 15。")


if __name__ == "__main__":
    asyncio.run(main())
