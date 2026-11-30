from fastapi import Depends
from fastapi.params import Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AuthException, PermissionDeniedException
from src.infra.database import get_db
from src.modules.user.model import User
from src.utils.jwt_utils import oauth2_scheme, verify_jwt

# oauth2_scheme  是  fastapi 自带的功能，从 Authorization 头中提取 bearer 开头的 token
# 以后前端发送请求；
# GET xxx
# Authorization: Bearer <你的令牌>


# 根据 token 的用户id ，查询用户的详细信息（未来包含角色、权限等）
async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """从 JWT token 中解析当前登录用户，用于保护接口"""
    try:
        payload = verify_jwt(token)
        user_id = int(payload.get("sub"))
    except Exception:
        raise AuthException("未登录或 token 已过期") from None

    user = await db.get(User, user_id)
    if not user:
        raise AuthException("用户不存在")
    if not user.is_active:
        raise AuthException("账号已被禁用")

    if payload.get("pwd_v", 0) != user.password_version:
        raise AuthException("登录状态已失效，请重新登录")
    if payload.get("jti"):
        from src.infra.redis_cache import get_redis_client

        redis = await get_redis_client()
        if await redis.exists(f"jwt:blacklist:{payload['jti']}"):
            raise AuthException("登录状态已失效，请重新登录")

    return user


def require_permission(code: str):
    async def _check(user: User = Depends(get_current_user)) -> User:
        import json

        from src.infra.redis_cache import get_redis_client

        redis = await get_redis_client()
        cache_key = f"perm:user:{user.id}"
        cached = await redis.get(cache_key)
        if cached is None:
            permissions = {
                permission.code
                for role in user.roles
                for permission in role.permissions
            }
            cached = json.dumps(
                {"is_superuser": user.is_superuser, "permissions": sorted(permissions)}
            )
            await redis.set(cache_key, cached, ex=600)
        values = json.loads(cached)
        if values["is_superuser"] or code in values["permissions"]:
            return user
        else:
            raise PermissionDeniedException(f"无权限: {code}")

    return _check


# api/v1/users?page=1&page_size=10&keyword=张三
# select * from users where name like '%张三%' limit 20,10
class PageParams:
    """通用分页参数，通过 Depends 注入到接口中"""

    def __init__(
        self,
        page: int = Query(1, ge=1, description="页码，从1开始"),
        page_size: int = Query(10, ge=1, le=100, description="每页条数"),
        keyword: str | None = Query(None, description="搜索关键词"),
    ):
        self.page = page
        self.page_size = page_size
        self.keyword = keyword

    # 动态计算 offset 值，用于 SQL 查询中的 LIMIT 子句
    @property
    def offset(self) -> int:
        """计算 SQL OFFSET"""
        return (self.page - 1) * self.page_size
