import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.security import OAuth2PasswordBearer

from src.core.config import get_settings

ALGORITHM = "HS256"

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


# 编码JWT，创建一个令牌。登录成功后，把用户信息传递过来。 生成的令牌以后发给前端。
# 前端每次请求都需要携带自己的授权令牌。
def encode_jwt(payload: dict, *, expire_minutes: int | None = None) -> str:
    settings = get_settings()
    payload_copy = payload.copy()
    payload_copy.setdefault("jti", secrets.token_urlsafe(16))
    payload_copy.setdefault("pwd_v", 0)
    payload_copy["exp"] = datetime.now(timezone.utc) + timedelta(
        minutes=settings.JWT_EXPIRE_MINUTES if expire_minutes is None else expire_minutes
    )
    payload_copy["iat"] = datetime.now(timezone.utc)
    return jwt.encode(payload_copy, key=settings.JWT_SECRET_KEY, algorithm=ALGORITHM)


# 解码JWT，验证令牌的有效性。[从令牌中获取用户信息]
# 每次请求到达后端时，从请求头中提取令牌，然后调用此函数验证令牌的有效性。
# 返回 当时用户的信息（payload里面不要放敏感数据）
def verify_jwt(token: str) -> dict:
    try:
        payload = jwt.decode(
            token, key=get_settings().JWT_SECRET_KEY, algorithms=[ALGORITHM]
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise Exception("token 已经过期") from None
    except jwt.InvalidTokenError:
        raise Exception("非法 token") from None
