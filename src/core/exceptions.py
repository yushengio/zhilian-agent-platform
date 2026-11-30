from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from loguru import logger

# 定义常用的错误码，错误消息
ERROR_CODE_400 = 400
ERROR_MSG_400 = "请求参数错误"

ERROR_CODE_404 = 404
ERROR_MSG_404 = "资源不存在"

ERROR_CODE_500 = 500
ERROR_MSG_500 = "服务器内部错误"

ERR_PERM_NOT_FOUND = 40003
ERR_PERM_NOT_FOUND_MSG = "权限不存在"


class BizException(Exception):
    """业务异常"""

    def __init__(self, code: int = 400, message: str = "业务异常"):
        self.code = code
        self.message = message


class AuthException(BizException):
    def __init__(self, message: str = "未登录或 token 已过期"):
        super().__init__(code=401, message=message)


class PermissionDeniedException(BizException):
    def __init__(self, message: str = "无权限"):
        super().__init__(code=403, message=message)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(BizException)
    async def biz_exception_handler(request: Request, exc: BizException):
        return JSONResponse(
            status_code=exc.code
            if isinstance(exc, (AuthException, PermissionDeniedException))
            else 200,
            content={"code": exc.code, "message": exc.message, "data": None},
            headers={"WWW-Authenticate": "Bearer"}
            if isinstance(exc, AuthException)
            else None,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.status_code, "message": message, "data": None},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error(f"Unhandled exception type: {type(exc).__name__}")
        return JSONResponse(
            status_code=500,
            content={"code": 500, "message": "服务器内部错误", "data": None},
        )
