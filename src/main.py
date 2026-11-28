from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from src.infra.minio_client import ensure_bucket_exists
from src.core.config import get_settings
from cryptography.fernet import Fernet
from src.middlewares.logging import LoggingMiddleware
from src.core.exceptions import register_exception_handlers
from src.core.logger import setup_logger
from src.infra.database import engine
from src.modules.user.api import router as user_router
from src.modules.captcha.api import router as captcha_router
from src.modules.auth.api import router as auth_router
from src.modules.permission.api import router as permission_router
from src.modules.role.api import router as role_router
from src.modules.provider.api import router as provider_router
from src.modules.model.api import router as model_router
from src.modules.prompt.api import router as prompt_router
from src.modules.knowledge.api import router as knowledge_router
from src.modules.tool.api import router as tool_router
from src.modules.agent.api import router as agent_router
from src.modules.conversation.api import router as conversation_router
from src.modules.analytics.api import router as analytics_router
from src.modules.analytics.dashboard_api import router as dashboard_router
from src.modules.chat.api import router as chat_router
from loguru import logger

_FERNET_KEY_COMMAND = 'python -c "from cryptography.fernet import Fernet; print' + '(Fernet.generate_key().decode())"'


# 使用上下文管理器感知项目的生命周期
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
import asyncio

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logger() # 配置日志组件
    settings = get_settings()
    if len(settings.JWT_SECRET_KEY) < 32:
        raise RuntimeError("JWT_SECRET_KEY 未配置或长度不足 32 个字符")
    if not settings.ENCRYPTION_KEY:
        raise RuntimeError(f"ENCRYPTION_KEY 未配置，请运行 `{_FERNET_KEY_COMMAND}` 生成")
    try:
        Fernet(settings.ENCRYPTION_KEY.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError(f"ENCRYPTION_KEY 无效，请运行 `{_FERNET_KEY_COMMAND}` 生成") from exc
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

    from src.modules.analytics.service import rebuild_daily_stats
    from src.infra.redis_cache import _redis_client
    async def refresh_stats():
        while True:
            try:
                now = datetime.now(timezone.utc) + timedelta(hours=8)
                if await _redis_client.set("chenguang:usage-daily-stats-lock", "1", nx=True, ex=590):
                    await rebuild_daily_stats(now.date() - timedelta(days=1), now.date())
            except Exception as exc:
                logger.warning(f"日用量汇总失败，异常类型: {type(exc).__name__}")
            await asyncio.sleep(600)
    stats_task = asyncio.create_task(refresh_stats())

    yield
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
    app = FastAPI(title=settings.APP_NAME, 
                  version="1.0.0",
                  debug=settings.APP_DEBUG,
                  lifespan=lifespan,
                  )


    # 注册中间件
    app.add_middleware(LoggingMiddleware)
    # 注册跨域中间件
    app.add_middleware(CORSMiddleware,
                       allow_origins=["http://localhost:3000","http://localhost:5173"],
                       allow_credentials=True,
                       allow_methods=["*"],
                       allow_headers=["*"])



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
    app.include_router(chat_router, prefix="/api/v1")

    return app

# 创建fastapi 应用
app = create_app()

# 健康检查路由； 能访问通，就代表应用启动
@app.get("/health")
async def root():
    # prometheus 规范约束，返回的 status 必须是 ok，代表健康
    return {"status": "ok"}
