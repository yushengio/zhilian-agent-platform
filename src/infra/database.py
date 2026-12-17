from sqlalchemy.ext.asyncio import AsyncSession as SQLAlchemyAsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.core.config import get_settings


class AsyncSession(SQLAlchemyAsyncSession):
    """提交后的副作用统一排队；回滚丢弃，显式提交与请求提交共用。"""
    async def commit(self):
        await super().commit()
        callbacks = self.info.pop("after_commit", [])
        for callback, args, kwargs in callbacks:
            await callback(*args, **kwargs)

    async def rollback(self):
        self.info.pop("after_commit", None)
        await super().rollback()


def after_commit(session, callback, *args, **kwargs):
    session.info.setdefault("after_commit", []).append((callback, args, kwargs))


settings = get_settings()

# 1. 创建引擎(连接池)
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,  # SQL 可能包含密码哈希等敏感数据，不写入日志
    pool_size=10,  # 连接池大小
    max_overflow=20,  # 超过连接池大小后，最多可以创建的连接数
    pool_timeout=30,  # 连接池获取连接的超时时间，单位秒
    pool_recycle=60 * 5,  # 连接池连接的最大空闲时间，单位秒
    pool_pre_ping=True,  # 连接池在获取连接时，会先测试连接是否可用
)


# 2. 创建会话工厂
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,  # 提交事务后，会话不会过期
)


# 3. 定义异步获取数据库会话连接
async def get_db() -> AsyncSession:
    """FastAPI 依赖注入，获取数据库会话连接 Depends(get_db)"""
    async with AsyncSessionLocal() as session:
        try:
            yield session  # 返回的session别人用
            await session.commit()  # 用完后自动提交事务
        except Exception as e:
            await session.rollback()  # 出错后回滚事务
            raise e  # 抛出异常，让FastAPI处理


def background_after_commit(session, background_tasks, callback, *args, **kwargs):
    """只在提交成功后加入响应后台任务，回滚时丢弃外部存储副作用。"""
    async def schedule():
        background_tasks.add_task(callback, *args, **kwargs)

    after_commit(session, schedule)
