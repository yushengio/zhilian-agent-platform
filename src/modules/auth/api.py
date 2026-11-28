from fastapi import APIRouter, Depends, Request
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import ResponseSchema
from src.core.deps import get_current_user
from src.infra.database import get_db
from src.infra.redis_cache import get_redis_client
from src.modules.audit.service import audit, audit_write_routes
from src.modules.auth.schema import LoginRequest, TokenResponse
from src.modules.auth.service import AuthService
from src.modules.user.model import User
from src.utils.jwt_utils import oauth2_scheme

router = APIRouter(prefix="/auth", tags=["Auth"])


# 依赖注入 AuthService
def get_auth_service(
    db: AsyncSession = Depends(get_db), redis: Redis = Depends(get_redis_client)
) -> AuthService:
    return AuthService(db, redis)


@router.post("/login", response_model=ResponseSchema[TokenResponse], summary="用户登录")
async def login(
    data: LoginRequest,
    request: Request,
    svc: AuthService = Depends(get_auth_service),
):
    # 可选代理头只在显式信任反向代理时使用。
    from src.core.config import get_settings

    ip = request.client.host if request.client else "unknown"
    if get_settings().TRUST_PROXY_HEADERS and request.headers.get("x-forwarded-for"):
        ip = request.headers["x-forwarded-for"].split(",", 1)[0].strip()
    data.__dict__["_client_ip"] = ip
    try:
        resp = await svc.login(data, ip)
        await svc.user_repo.db.commit()
    except Exception as exc:
        if hasattr(exc, "code"):
            await audit(
                request,
                None,
                "login_failed",
                "auth",
                resource_name=data.username,
                status="failure",
                error_message=type(exc).__name__,
            )
        raise
    current = await svc.user_repo.get_by_username(data.username)
    await audit(
        request,
        current,
        "login",
        "auth",
        resource_id=current.id,
        resource_name=current.username,
    )
    return ResponseSchema(data=resp)


@router.post("/logout", summary="退出登录")
async def logout(
    user: User = Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
    redis=Depends(get_redis_client),
):
    from datetime import datetime, timezone

    from src.utils.jwt_utils import verify_jwt

    payload = verify_jwt(token)
    jti = payload.get("jti")
    if jti:
        ttl = max(
            1, int(payload.get("exp", 0) - datetime.now(timezone.utc).timestamp())
        )
        await redis.set(f"jwt:blacklist:{jti}", "1", ex=ttl)
    return ResponseSchema(message="退出成功")


@router.get("/me/permissions", summary="当前用户权限")
async def my_permissions(user: User = Depends(get_current_user)):
    codes = {permission.code for role in user.roles for permission in role.permissions}
    if user.is_superuser:
        codes.update(
            {
                "analytics:read",
                "conversation:read",
                "conversation:annotate",
                "conversation:export",
            }
        )
    return ResponseSchema(data={"permissions": sorted(codes)})


audit_write_routes(router, "auth")
