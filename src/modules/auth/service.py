from datetime import datetime, timezone

from loguru import logger
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BizException
from src.modules.auth.schema import LoginRequest, TokenResponse
from src.modules.captcha.schema import CaptchaVerifyRequest
from src.modules.captcha.service import CaptchaService
from src.modules.user.repository import UserRepository
from src.utils.jwt_utils import encode_jwt
from src.utils.password_utils import hash_password, verify_password

_DUMMY_HASH = hash_password("fixed-nonexistent-account-password")

# 未来推荐，每个svc 注入 db: AsyncSession 和 redis: Redis


class AuthService:
    def __init__(self, db: AsyncSession, redis: Redis):
        self.db = db
        self.captcha_svc = CaptchaService(redis)
        self.user_repo = UserRepository(db)

    async def login(
        self, data: LoginRequest, client_ip: str = "unknown"
    ) -> TokenResponse:
        try:
            from src.modules.system_settings.service import get_effective_values

            settings = await get_effective_values(self.db, self.captcha_svc.redis)
            max_failures = settings["login_max_failures"]
            lock_minutes = settings["login_lock_minutes"]
            ip_count = await self.captcha_svc.redis.incr(f"login:ip:{client_ip}")
            if ip_count == 1:
                await self.captcha_svc.redis.expire(f"login:ip:{client_ip}", 60)
            if ip_count > 20:
                raise BizException(code=429, message="登录失败，请稍后再试")
            username_key = f"login:fail:{data.username.lower()}"
            if int(await self.captcha_svc.redis.get(username_key) or 0) >= max_failures:
                ttl = await self.captcha_svc.redis.ttl(username_key)
                raise BizException(
                    code=10005,
                    message=f"登录失败次数过多，请 {max(1, ttl // 60 + 1)} 分钟后再试",
                )
            captcha_verify_req = CaptchaVerifyRequest(
                key=data.captcha_key,
                code=data.captcha_code,
            )
            await self.captcha_svc.verify_captcha(captcha_verify_req)

            user = await self.user_repo.get_by_username(data.username)
            if not user:
                verify_password(data.password, _DUMMY_HASH)
                await self._login_failed(username_key, max_failures, lock_minutes)
                raise BizException(code=10003, message="用户名或密码错误")
            if not user.is_active:
                raise BizException(code=10003, message="用户名或密码错误")
            if not verify_password(data.password, user.hashed_password):
                await self._login_failed(username_key, max_failures, lock_minutes)
                raise BizException(code=10003, message="用户名或密码错误")

            await self.captcha_svc.redis.delete(username_key)

            user.last_login = datetime.now(timezone.utc).replace(tzinfo=None)
            await self.user_repo.update(user)
            payload = {
                "sub": str(user.id),
                "username": user.username,
                "email": user.email,
                "pwd_v": user.password_version,
            }
            token = encode_jwt(payload, expire_minutes=settings["jwt_expire_minutes"])
            logger.info(f"用户登录成功: username={data.username}")
            return TokenResponse(access_token=token)
        except BizException:
            logger.warning("用户登录失败")
            raise

    async def _login_failed(self, key: str, max_failures: int, lock_minutes: int):
        count = await self.captcha_svc.redis.incr(key)
        # 固定窗口：首次失败开启计时，后续失败不延长窗口。
        if count == 1:
            await self.captcha_svc.redis.expire(key, lock_minutes * 60)
