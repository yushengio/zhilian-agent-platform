from fastapi import APIRouter, Depends, Request
from redis.asyncio.client import Redis

from src.core.base_schema import ResponseSchema
from src.core.exceptions import BizException
from src.core.request_utils import get_client_ip
from src.infra.redis_cache import get_redis_client
from src.modules.captcha.schema import CaptchaRead
from src.modules.captcha.service import CaptchaService

router = APIRouter(prefix="/captcha", tags=["验证码"])


# 注入 CaptchaService 依赖、 CaptchaService 依赖 redis
def get_captcha_service(redis: Redis = Depends(get_redis_client)) -> CaptchaService:
    return CaptchaService(redis=redis)


#  GET /api/v1/captcha 获取验证码
@router.get("", response_model=ResponseSchema[CaptchaRead], summary="获取验证码")
async def get_captcha(
    request: Request,
    svc: CaptchaService = Depends(get_captcha_service),
):
    key = f"captcha:rate:{get_client_ip(request)}"
    count = await svc.redis.incr(key)
    if count == 1:
        await svc.redis.expire(key, 60)
    if count > 30:
        raise BizException(code=429, message="验证码请求过于频繁，请稍后再试")
    captcha = await svc.create_captcha()
    return ResponseSchema[CaptchaRead](data=captcha)
