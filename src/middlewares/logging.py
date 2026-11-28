import time
import uuid
from contextvars import ContextVar

from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

request_id_context: ContextVar[str] = ContextVar("request_id", default="-")


# 日志中间件； 用于记录请求的处理时间。
class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        start = time.perf_counter()
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_context.set(request_id)
        logger.info(f"--> request_id={request_id} {request.method} {request.url.path}")

        # 放行请求。
        try:
            response = await call_next(request)
        except Exception:
            request_id_context.reset(token)
            raise

        elapsed = (time.perf_counter() - start) * 1000
        logger.info(
            f"<-- request_id={request_id} {request.method} {request.url.path} "
            f"status={response.status_code} {elapsed:.2f}ms"
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        request_id_context.reset(token)
        return response
