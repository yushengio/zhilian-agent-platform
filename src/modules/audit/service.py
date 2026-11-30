from datetime import datetime, time, timedelta, timezone
from functools import wraps

from fastapi import Request
from fastapi.routing import APIRoute
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.request_utils import get_client_ip
from src.infra.database import AsyncSessionLocal
from src.modules.audit.model import AuditLog
from src.modules.user.model import User

AUDIT_EXCLUDED_SUFFIXES = (
    "/login",
    "/logout",
    "/captcha",
    "/chat",
    "/stream",
    "/feedback",
    "/test",
    "/retrieval-test",
    "/reindex",
)


def audit_write_routes(router, module: str):
    """显式为该模块写入路由包审计记录，读接口不被包装。"""
    for route in router.routes:
        if not isinstance(route, APIRoute) or not (route.methods or set()).intersection(
            {"POST", "PUT", "PATCH", "DELETE"}
        ):
            continue
        if any(route.path.endswith(suffix) for suffix in AUDIT_EXCLUDED_SUFFIXES):
            continue
        endpoint = route.endpoint
        if getattr(endpoint, "__audit_wrapped__", False):
            continue
        method = next(
            iter(
                (route.methods or set()).intersection(
                    {"POST", "PUT", "PATCH", "DELETE"}
                )
            )
        )
        leaf = route.path.rstrip("/").split("/")[-1]
        action = {"DELETE": "delete", "PUT": "update", "PATCH": "update"}.get(
            method, "create"
        )
        if leaf in {
            "publish",
            "rollback",
            "start",
            "stop",
            "enable",
            "disable",
            "acknowledge",
            "resolve",
        }:
            action = leaf if leaf not in {"enable", "disable"} else "update"
        if leaf in {"roles", "permissions"} and method == "PUT":
            action = "assign"
        if "export" in route.path:
            action = "export"
        if "settings" in route.path or "config" in route.path:
            action = "config"

        @wraps(endpoint)
        async def audited_endpoint(
            *args,
            __endpoint=endpoint,
            __module=module,
            __action=action,
            __route=route,
            **kwargs,
        ):
            request = next(
                (
                    value
                    for value in (*args, *kwargs.values())
                    if isinstance(value, Request)
                ),
                None,
            )
            user = next(
                (
                    value
                    for value in (*args, *kwargs.values())
                    if isinstance(value, User)
                ),
                None,
            )
            resource_id = next(
                (
                    value
                    for key, value in kwargs.items()
                    if key.endswith("_id") and isinstance(value, (int, str))
                ),
                None,
            )
            if user is None and request:
                authorization = request.headers.get("authorization", "")
                if authorization.startswith("Bearer "):
                    try:
                        from src.infra.database import AsyncSessionLocal
                        from src.utils.jwt_utils import verify_jwt

                        payload = verify_jwt(authorization.removeprefix("Bearer "))
                        async with AsyncSessionLocal() as db:
                            user = await db.get(User, int(payload["sub"]))
                    except Exception:
                        user = None
            audit_user_id = user.id if user is not None else None
            audit_username = user.username if user is not None else None
            if user is not None:
                from types import SimpleNamespace

                user = SimpleNamespace(id=audit_user_id, username=audit_username)
            detail = {
                "route": __route.path,
                "method": next(
                    iter(
                        (__route.methods or set()).intersection(
                            {"POST", "PUT", "PATCH", "DELETE"}
                        )
                    )
                ),
            }
            db_session = next(
                (
                    value
                    for value in (*args, *kwargs.values())
                    if isinstance(value, AsyncSession)
                ),
                None,
            )
            try:
                result = await __endpoint(*args, **kwargs)
            except Exception as exc:
                if db_session is not None:
                    await db_session.rollback()
                if request:
                    await audit(
                        request,
                        user,
                        "delete" if __action == "delete" else __action,
                        __module,
                        resource_id=resource_id,
                        detail=detail,
                        status="failure",
                        error_message=type(exc).__name__,
                    )
                raise
            if db_session is not None:
                await db_session.commit()
            if request:
                await audit(
                    request,
                    user,
                    __action,
                    __module,
                    resource_id=resource_id,
                    detail=detail,
                )
            return result

        audited_endpoint.__audit_wrapped__ = True
        route.endpoint = audited_endpoint


async def audit(
    request: Request,
    user: User | None,
    action: str,
    module: str,
    *,
    resource_id=None,
    resource_name=None,
    detail: dict | None = None,
    status="success",
    error_message: str | None = None,
):
    # 审计是独立事务；失败不得改变业务事务及返回值，也不把不可信内容写进警告。
    try:
        import json

        from loguru import logger

        def bounded(value, size):
            return str(value)[:size] if value is not None else None

        if detail is not None:
            encoded = json.dumps(detail, ensure_ascii=False, default=str)
            if len(encoded.encode("utf-8")) > 4096:
                preview = encoded.encode("utf-8")[:3000].decode("utf-8", errors="ignore")
                detail = {"truncated": True, "preview": preview}
                while len(json.dumps(detail, ensure_ascii=False).encode("utf-8")) > 4096:
                    detail["preview"] = detail["preview"][:-100]
        async with AsyncSessionLocal() as db:
            db.add(AuditLog(
                user_id=user.id if user else None,
                username=bounded(user.username if user else None, 100),
                action=bounded(action, 30), module=bounded(module, 30),
                resource_id=bounded(resource_id, 100), resource_name=bounded(resource_name, 200),
                detail=detail, ip_address=bounded(get_client_ip(request), 45),
                user_agent=bounded(request.headers.get("user-agent"), 500),
                status=bounded(status, 20), error_message=bounded(error_message, 4000),
            ))
            await db.commit()
    except Exception:
        from loguru import logger
        logger.warning("审计日志写入失败")


async def purge_expired_audit_logs():
    from src.infra.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        from src.modules.system_settings.service import get_effective_values

        values = await get_effective_values(db)
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=values["audit_retention_days"])
        await db.execute(
            AuditLog.__table__.delete().where(AuditLog.created_at < cutoff)
        )
        await db.commit()


async def list_audit_logs(
    db: AsyncSession,
    *,
    page=1,
    page_size=20,
    keyword=None,
    user_id=None,
    module=None,
    action=None,
    status=None,
    start_date=None,
    end_date=None,
):
    query = select(AuditLog)
    if keyword:
        query = query.where(
            or_(
                AuditLog.username.like(f"%{keyword}%"),
                AuditLog.resource_name.like(f"%{keyword}%"),
            )
        )
    if user_id is not None:
        query = query.where(AuditLog.user_id == user_id)
    if module:
        query = query.where(AuditLog.module == module)
    if action:
        query = query.where(AuditLog.action == action)
    if status:
        query = query.where(AuditLog.status == status)
    if start_date:
        query = query.where(
            AuditLog.created_at >= datetime.combine(start_date, time.min)
        )
    if end_date:
        query = query.where(
            AuditLog.created_at
            < datetime.combine(end_date + timedelta(days=1), time.min)
        )
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        (
            await db.scalars(
                query.order_by(AuditLog.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "username": r.username,
                "action": r.action,
                "module": r.module,
                "resource_id": r.resource_id,
                "resource_name": r.resource_name,
                "detail": r.detail,
                "ip_address": r.ip_address,
                "user_agent": r.user_agent,
                "status": r.status,
                "error_message": r.error_message,
                "created_at": r.created_at,
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
