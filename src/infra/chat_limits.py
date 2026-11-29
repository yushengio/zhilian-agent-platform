import asyncio
import secrets
import time

import anyio
from fastapi import Depends, HTTPException

from src.core.deps import get_current_user
from src.infra.database import get_db
from src.infra.redis_cache import get_redis_client
from src.modules.system_settings.service import get_effective_values

_ACQUIRE = """
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], 60) end
if n > tonumber(ARGV[1]) then return {0, redis.call('TTL', KEYS[1])} end
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', ARGV[2])
if redis.call('ZCARD', KEYS[2]) >= 3 then return {0, 1} end
redis.call('ZADD', KEYS[2], ARGV[3], ARGV[4])
redis.call('EXPIRE', KEYS[2], 90)
return {1, 0}
"""


class ChatLease:
    def __init__(self, redis, key, token):
        self.redis, self.key, self.token = redis, key, token

    async def release(self):
        await self.redis.zrem(self.key, self.token)

    async def wrap(self, stream):
        async def renew():
            while True:
                await asyncio.sleep(30)
                await self.redis.zadd(self.key, {self.token: time.time() + 90}, xx=True)
                await self.redis.expire(self.key, 90)

        task = asyncio.create_task(renew())
        try:
            async for event in stream:
                yield event
        finally:
            # Starlette断开连接采用AnyIO取消域，清理过程整体屏蔽重复取消。
            with anyio.CancelScope(shield=True):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                try:
                    await stream.aclose()
                finally:
                    await self.release()


async def acquire_chat_slot(user_id, db, redis):
    values = await get_effective_values(db, redis)
    token = secrets.token_urlsafe(18)
    key = f"chat:active:{user_id}"
    now = time.time()
    accepted, retry = await redis.eval(
        _ACQUIRE, 2, f"chat:rate:{user_id}", key,
        values["chat_rate_limit_per_minute"], now, now + 90, token,
    )
    if not accepted:
        raise HTTPException(429, "对话请求过于频繁或同时进行的对话已达3个", headers={"Retry-After": str(max(1, retry))})
    return ChatLease(redis, key, token)


async def chat_quota(user=Depends(get_current_user), db=Depends(get_db), redis=Depends(get_redis_client)):
    lease = await acquire_chat_slot(user.id, db, redis)
    try:
        yield lease
    finally:
        # 准备阶段失败或响应未开始时也能释放；ZREM 可重复调用。
        with anyio.CancelScope(shield=True):
            await lease.release()
