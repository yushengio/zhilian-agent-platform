from io import StringIO
from unittest.mock import AsyncMock

import pytest
from loguru import logger
from sqlalchemy import func, select

from src.core.config import get_settings
from src.core.deps import get_current_user
from src.infra.database import AsyncSessionLocal
from src.infra.redis_cache import _redis_client
from src.main import app, lifespan
from src.modules.captcha.schema import CaptchaVerifyRequest
from src.modules.captcha.service import CaptchaService
from src.modules.permission.constants import PERMISSIONS
from src.modules.permission.model import Permission
from src.modules.role.model import Role
from src.modules.user.model import User
from src.utils.jwt_utils import encode_jwt
from src.utils.password_utils import hash_password, verify_password


async def add_user(
    username: str,
    *,
    permissions: list[str] = None,
    superuser: bool = False,
    active: bool = True,
) -> User:
    async with AsyncSessionLocal() as session:
        user = User(
            username=username,
            email=f"{username}@example.com",
            hashed_password=hash_password("test-password"),
            is_superuser=superuser,
            is_active=active,
        )
        if permissions is not None:
            existing = {
                permission.code: permission
                for permission in (
                    await session.scalars(
                        select(Permission).where(Permission.code.in_(permissions))
                    )
                ).all()
            }
            for code in permissions:
                if code not in existing:
                    existing[code] = Permission(code=code, name=code)
                    session.add(existing[code])
            await session.flush()
            role = Role(code=f"{username}-role", name="测试角色")
            role.permissions = list(existing.values())
            user.roles = [role]
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


def token_for(user: User) -> str:
    return encode_jwt({"sub": str(user.id), "username": user.username})


@pytest.mark.asyncio(loop_scope="session")
async def test_missing_token_returns_http_401(client):
    response = await client.get("/api/v1/providers")
    assert response.status_code == 401
    assert response.json()["code"] == 401
    assert response.json()["data"] is None
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio(loop_scope="session")
async def test_forged_token_returns_http_401(client):
    response = await client.get(
        "/api/v1/providers", headers={"Authorization": "Bearer forged"}
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio(loop_scope="session")
async def test_unknown_and_disabled_users_are_rejected(client):
    unknown = encode_jwt({"sub": "999999", "username": "missing"})
    response = await client.get(
        "/api/v1/providers", headers={"Authorization": f"Bearer {unknown}"}
    )
    assert response.status_code == 401
    disabled = await add_user("disabled-user", active=False)
    response = await client.get(
        "/api/v1/providers", headers={"Authorization": f"Bearer {token_for(disabled)}"}
    )
    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_viewer_can_read_but_cannot_create_provider(client):
    from scripts.seed_admin import seed_admin

    await seed_admin()
    async with AsyncSessionLocal() as session:
        viewer_role = await session.scalar(select(Role).where(Role.code == "viewer"))
        user = User(
            username="viewer-user",
            email="viewer-user@example.com",
            hashed_password=hash_password("test-password"),
        )
        user.roles = [viewer_role]
        session.add(user)
        await session.commit()
        await session.refresh(user)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    assert (await client.get("/api/v1/providers", headers=headers)).status_code == 200
    response = await client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "P", "type": "custom", "endpoint": "http://localhost"},
    )
    assert response.status_code == 403
    assert response.json()["message"] == "无权限: provider:create"


@pytest.mark.asyncio(loop_scope="session")
async def test_create_permission_allows_provider_creation(client):
    user = await add_user("creator-user", permissions=["provider:create"])
    response = await client.post(
        "/api/v1/providers",
        headers={"Authorization": f"Bearer {token_for(user)}"},
        json={"name": "P", "type": "custom", "endpoint": "https://provider.test"},
    )
    assert response.status_code == 200
    assert response.json()["code"] == 200


@pytest.mark.asyncio(loop_scope="session")
async def test_superuser_can_access_business_endpoints(client):
    user = await add_user("root-user", superuser=True)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    assert (await client.get("/api/v1/providers", headers=headers)).status_code == 200
    assert (
        await client.post(
            "/api/v1/providers",
            headers=headers,
            json={"name": "P", "type": "custom", "endpoint": "http://localhost"},
        )
    ).status_code == 200


@pytest.mark.asyncio(loop_scope="session")
async def test_role_and_permission_lists_accept_both_slash_forms(client):
    user = await add_user("list-root", superuser=True)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    for resource in ("roles", "permissions"):
        plain = await client.get(f"/api/v1/{resource}", headers=headers)
        slash = await client.get(f"/api/v1/{resource}/", headers=headers)
        assert plain.status_code == slash.status_code == 200
        assert plain.json() == slash.json()


@pytest.mark.asyncio(loop_scope="session")
async def test_user_creation_requires_authentication(client):
    response = await client.post(
        "/api/v1/users",
        json={"username": "x", "email": "x@example.com", "password": "test-password"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_public_captcha_post_is_removed(client):
    response = await client.post("/api/v1/captcha", json={"key": "x", "code": "x"})
    assert response.status_code in (404, 405)


@pytest.mark.asyncio(loop_scope="session")
async def test_captcha_is_consumed_even_when_code_is_wrong():
    redis = AsyncMock()
    redis.getdel.return_value = "ABCD"
    service = CaptchaService(redis)
    with pytest.raises(Exception):
        await service.verify_captcha(CaptchaVerifyRequest(key="key", code="wrong"))
    redis.getdel.assert_awaited_once_with("captcha:key")


@pytest.mark.asyncio
async def test_login_success_and_business_failures(client):
    user = await add_user("login-user")
    captcha = (await client.get("/api/v1/captcha")).json()["data"]
    code = await _redis_client.get(f"captcha:{captcha['key']}")
    success = await client.post(
        "/api/v1/auth/login",
        json={
            "username": user.username,
            "password": "test-password",
            "captcha_key": captcha["key"],
            "captcha_code": code,
        },
    )
    assert success.status_code == 200 and success.json()["data"]["access_token"]

    for username, password, expected in (
        (user.username, "bad-password", 10003),
        ("missing-user", "bad-password", 10003),
    ):
        captcha = (await client.get("/api/v1/captcha")).json()["data"]
        code = await _redis_client.get(f"captcha:{captcha['key']}")
        response = await client.post(
            "/api/v1/auth/login",
            json={
                "username": username,
                "password": password,
                "captcha_key": captcha["key"],
                "captcha_code": code,
            },
        )
        assert response.status_code == 200
        assert response.json()["code"] == expected


@pytest.mark.asyncio
async def test_wrong_captcha_key_cannot_be_reused(client):
    captcha = (await client.get("/api/v1/captcha")).json()["data"]
    correct = await _redis_client.get(f"captcha:{captcha['key']}")
    body = {
        "username": "missing-user",
        "password": "anything",
        "captcha_key": captcha["key"],
    }
    first = await client.post(
        "/api/v1/auth/login", json={**body, "captcha_code": "WRNG"}
    )
    second = await client.post(
        "/api/v1/auth/login", json={**body, "captcha_code": correct}
    )
    assert first.json()["code"] == 10002
    assert second.json()["code"] == 10001


@pytest.mark.asyncio(loop_scope="session")
async def test_seeded_admin_logs_in_and_token_is_not_logged(client):
    from scripts.seed_admin import seed_admin

    await seed_admin()
    settings = get_settings()
    captcha = (await client.get("/api/v1/captcha")).json()["data"]
    code = await _redis_client.get(f"captcha:{captcha['key']}")
    log_output = StringIO()
    sink_id = logger.add(log_output, format="{message}")
    try:
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "username": settings.ADMIN_USERNAME,
                "password": settings.ADMIN_PASSWORD,
                "captcha_key": captcha["key"],
                "captcha_code": code,
            },
        )
        token = login.json()["data"]["access_token"]
        assert token not in log_output.getvalue()
    finally:
        logger.remove(sink_id)
    headers = {"Authorization": f"Bearer {token}"}
    for path in (
        "/api/v1/providers",
        "/api/v1/agents",
        "/api/v1/roles",
        "/api/v1/roles/",
    ):
        response = await client.get(path, headers=headers)
        assert response.status_code == 200
        assert response.json()["code"] == 200


@pytest.mark.asyncio(loop_scope="session")
async def test_short_jwt_secret_rejects_application_start(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "short")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY.*32"):
        async with lifespan(app):
            pass


@pytest.mark.asyncio(loop_scope="session")
async def test_invalid_fernet_key_rejects_application_start(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "0123456789abcdef" * 4)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "invalid-key")
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY.*Fernet.generate_key"):
        async with lifespan(app):
            pass


def test_all_business_routes_require_current_user_dependency():
    public = {
        ("GET", "/api/v1/captcha"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/open/agents/{agent_id}/chat"),
        ("GET", "/api/v1/settings/public"),
    }

    def has_current_user(dependant) -> bool:
        if dependant.call is get_current_user:
            return True
        return any(has_current_user(child) for child in dependant.dependencies)

    for route in app.routes:
        if not hasattr(route, "dependant") or not route.path.startswith("/api/v1/"):
            continue
        for method in route.methods or set():
            if (method, route.path) in public:
                continue
            assert has_current_user(route.dependant), (
                f"{method} {route.path} 缺少认证依赖"
            )


@pytest.mark.asyncio
async def test_seed_admin_is_idempotent_and_reset_password_works(client):
    from scripts.seed_admin import seed_admin

    await seed_admin()
    async with AsyncSessionLocal() as session:
        counts_before = (
            await session.scalar(select(func.count()).select_from(Permission)),
            await session.scalar(select(func.count()).select_from(Role)),
        )
    created_permissions, created_roles, admin_created = await seed_admin()
    assert (created_permissions, created_roles, admin_created) == (0, 0, False)
    async with AsyncSessionLocal() as session:
        counts_after = (
            await session.scalar(select(func.count()).select_from(Permission)),
            await session.scalar(select(func.count()).select_from(Role)),
        )
        admin = await session.scalar(
            select(User).where(User.username == get_settings().ADMIN_USERNAME)
        )
        admin.hashed_password = hash_password("old-password")
        await session.commit()
    assert counts_before == counts_after
    await seed_admin(reset_password=True)
    async with AsyncSessionLocal() as session:
        admin = await session.scalar(
            select(User).where(User.username == get_settings().ADMIN_USERNAME)
        )
        assert verify_password(get_settings().ADMIN_PASSWORD, admin.hashed_password)
    captcha = (await client.get("/api/v1/captcha")).json()["data"]
    code = await _redis_client.get(f"captcha:{captcha['key']}")
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "username": get_settings().ADMIN_USERNAME,
            "password": get_settings().ADMIN_PASSWORD,
            "captcha_key": captcha["key"],
            "captcha_code": code,
        },
    )
    assert login.status_code == 200 and login.json()["code"] == 200


def test_permission_catalog_includes_all_future_read_permissions():
    codes = {code for code, _ in PERMISSIONS}
    assert {"conversation:read", "analytics:read"} <= codes
