import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet
from fastapi import FastAPI
from loguru import logger
from sqlalchemy import select
from starlette.middleware.cors import CORSMiddleware

from src.core.config import get_settings
from src.core.exceptions import register_exception_handlers
from src.core.logger import setup_logger
from src.infra.database import engine
from src.infra.minio_client import ensure_bucket_exists
from src.middlewares.logging import LoggingMiddleware
from src.modules.agent.api import router as agent_router
from src.modules.analytics.api import router as analytics_router
from src.modules.analytics.dashboard_api import router as dashboard_router
from src.modules.auth.api import router as auth_router
from src.modules.captcha.api import router as captcha_router
from src.modules.chat.api import router as chat_router
from src.modules.conversation.api import router as conversation_router
from src.modules.knowledge.api import router as knowledge_router
from src.modules.model.api import router as model_router
from src.modules.permission.api import router as permission_router
from src.modules.prompt.api import router as prompt_router
from src.modules.provider.api import router as provider_router
from src.modules.role.api import router as role_router
from src.modules.tool.api import router as tool_router
from src.modules.user.api import router as user_router

_FERNET_KEY_COMMAND = (
    'python -c "from cryptography.fernet import Fernet; print'
    + '(Fernet.generate_key().decode())"'
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logger()  # 配置日志组件
    settings = get_settings()
    if len(settings.JWT_SECRET_KEY) < 32:
        raise RuntimeError("JWT_SECRET_KEY 未配置或长度不足 32 个字符")
    if settings.APP_ENV == "prod" and settings.APP_DEBUG:
        raise RuntimeError("APP_ENV=prod 时必须设置 APP_DEBUG=false")
    if settings.APP_ENV == "prod" and settings.LLM_FAKE_MODE:
        raise RuntimeError("APP_ENV=prod 时禁止设置 LLM_FAKE_MODE=true")
    if not settings.ENCRYPTION_KEY:
        raise RuntimeError(
            f"ENCRYPTION_KEY 未配置，请运行 `{_FERNET_KEY_COMMAND}` 生成"
        )
    try:
        Fernet(settings.ENCRYPTION_KEY.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            f"ENCRYPTION_KEY 无效，请运行 `{_FERNET_KEY_COMMAND}` 生成"
        ) from exc
    logger.info(f"{settings.APP_NAME} 启动.. | 使用环境： {settings.APP_ENV}")
    # 应用启动时执行
    # 确保 MinIO 桶的存在
    try:
        ensure_bucket_exists()
    except Exception as e:
        logger.error(f"minio 桶创建失败，文件上传功能将无法使用：{e}")

    try:
        from src.modules.knowledge.processing.pipeline import recover_pending_documents

        recovered = await recover_pending_documents()
        logger.info(f"知识库待处理文档恢复调度完成: {recovered}")
    except Exception as exc:
        logger.warning(f"知识库待处理文档恢复失败，异常类型: {type(exc).__name__}")

    from src.infra.redis_cache import _redis_client
    from src.modules.analytics.service import rebuild_daily_stats

    async def refresh_stats():
        while True:
            try:
                now = datetime.now(timezone.utc) + timedelta(hours=8)
                if await _redis_client.set(
                    "chenguang:usage-daily-stats-lock", "1", nx=True, ex=590
                ):
                    await rebuild_daily_stats(
                        now.date() - timedelta(days=1), now.date()
                    )
            except Exception as exc:
                logger.warning(f"日用量汇总失败，异常类型: {type(exc).__name__}")
            await asyncio.sleep(600)

    stats_task = asyncio.create_task(refresh_stats())

    from src.modules.alert.service import evaluate_alert_rules

    async def evaluate_alerts():
        while True:
            try:
                if await _redis_client.set(
                    "chenguang:alert-evaluation-lock", "1", nx=True, ex=290
                ):
                    from src.infra.database import AsyncSessionLocal

                    async with AsyncSessionLocal() as db:
                        await evaluate_alert_rules(db)
            except Exception as exc:
                logger.warning(f"告警规则评估失败，异常类型: {type(exc).__name__}")
            await asyncio.sleep(300)

    alert_task = asyncio.create_task(evaluate_alerts())

    async def purge_audit_logs():
        while True:
            try:
                if await _redis_client.set(
                    "chenguang:audit-purge-lock", "1", nx=True, ex=86300
                ):
                    from src.modules.audit.service import purge_expired_audit_logs

                    await purge_expired_audit_logs()
            except Exception as exc:
                logger.warning(f"审计日志清理失败，异常类型: {type(exc).__name__}")
            await asyncio.sleep(86400)

    audit_task = asyncio.create_task(purge_audit_logs())

    async def flush_api_key_usage():
        while True:
            try:
                if await _redis_client.set(
                    "chenguang:api-key-usage-lock", "1", nx=True, ex=55
                ):
                    from src.infra.database import AsyncSessionLocal
                    from src.modules.api_key.model import ApiKey

                    async with AsyncSessionLocal() as db:
                        keys = (await db.scalars(select(ApiKey))).all()
                        for key in keys:
                            count = await _redis_client.get(f"apikey:usage:{key.id}")
                            if count:
                                key.usage_count += int(count)
                                await _redis_client.delete(f"apikey:usage:{key.id}")
                            used = await _redis_client.get(f"apikey:last-used:{key.id}")
                            if used:
                                key.last_used_at = datetime.fromisoformat(used)
                        await db.commit()
            except Exception as exc:
                logger.warning(f"API Key 用量回写失败，异常类型: {type(exc).__name__}")
            await asyncio.sleep(60)

    api_key_task = asyncio.create_task(flush_api_key_usage())

    yield
    for task in (alert_task, audit_task, api_key_task):
        task.cancel()
    for task in (alert_task, audit_task, api_key_task):
        try:
            await task
        except asyncio.CancelledError:
            pass
    stats_task.cancel()
    try:
        await stats_task
    except asyncio.CancelledError:
        pass
    # 应用关闭时执行
    # 关闭数据库连接池
    await engine.dispose()
    logger.info(f"{settings.APP_NAME} 关闭.. ")


def create_app() -> FastAPI:
    settings = get_settings()

    # 创建应用
    # 注册生命周期管理器
    is_production = settings.APP_ENV == "prod"
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        debug=settings.APP_DEBUG,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
        lifespan=lifespan,
    )

    # 注册中间件
    app.add_middleware(LoggingMiddleware)
    # 注册跨域中间件
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            origin.strip()
            for origin in settings.CORS_ORIGINS.split(",")
            if origin.strip()
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 注册异常处理器
    register_exception_handlers(app)

    # 注册路由
    app.include_router(user_router, prefix="/api/v1")
    app.include_router(captcha_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(permission_router, prefix="/api/v1")
    app.include_router(role_router, prefix="/api/v1")

    app.include_router(provider_router, prefix="/api/v1")
    app.include_router(model_router, prefix="/api/v1")
    app.include_router(prompt_router, prefix="/api/v1")
    app.include_router(knowledge_router, prefix="/api/v1")
    app.include_router(tool_router, prefix="/api/v1")
    app.include_router(agent_router, prefix="/api/v1")
    app.include_router(conversation_router, prefix="/api/v1")
    app.include_router(analytics_router, prefix="/api/v1")
    app.include_router(dashboard_router, prefix="/api/v1")
    from src.modules.alert.api import router as alert_router
    from src.modules.api_key.api import open_router
    from src.modules.api_key.api import router as api_key_router
    from src.modules.audit.api import router as audit_router
    from src.modules.system_settings.api import router as system_settings_router

    app.include_router(api_key_router, prefix="/api/v1")
    app.include_router(open_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")
    app.include_router(alert_router, prefix="/api/v1")
    app.include_router(system_settings_router, prefix="/api/v1")
    app.include_router(chat_router, prefix="/api/v1")

    return app


# 创建fastapi 应用
app = create_app()


# 健康检查路由； 能访问通，就代表应用启动
@app.get("/health")
async def root():
    # prometheus 规范约束，返回的 status 必须是 ok，代表健康
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness():
    checks = {"mysql": False, "redis": False, "minio": False, "milvus": False}
    try:
        from sqlalchemy import text

        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        checks["mysql"] = True
    except Exception:
        pass
    try:
        from src.infra.redis_cache import _redis_client

        await _redis_client.ping()
        checks["redis"] = True
    except Exception:
        pass
    try:
        from src.infra.minio_client import get_minio_client

        await asyncio.to_thread(
            get_minio_client().bucket_exists, get_settings().MINIO_BUCKET
        )
        checks["minio"] = True
    except Exception:
        pass
    try:
        from src.infra import milvus_client

        await asyncio.to_thread(milvus_client._get_client().list_collections)
        checks["milvus"] = True
    except Exception:
        pass
    from fastapi.responses import JSONResponse

    status_code = 200 if all(checks.values()) else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if status_code == 200 else "not_ready",
            "checks": checks,
        },
    )
