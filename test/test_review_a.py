import asyncio
import csv
import io
import time

import pytest
from sqlalchemy import select
from starlette.requests import Request

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.infra.redis_cache import _redis_client as redis
from src.modules.audit.model import AuditLog
from test.test_security import add_user, token_for


async def login(client, username, password="wrong-password"):
    await redis.set("captcha:review", "1234", ex=60)
    return (await client.post("/api/v1/auth/login", json={"username": username, "password": password, "captcha_key": "review", "captcha_code": "1234"})).json()


@pytest.mark.asyncio(loop_scope="session")
async def test_a1_login_threshold_full_http(client):
    await add_user("review-login")
    for _ in range(4):
        assert (await login(client, "review-login"))["code"] == 10003
    assert (await login(client, "review-login", "test-password"))["code"] == 200
    assert not await redis.exists("login:fail:review-login")
    for _ in range(5):
        await login(client, "review-login")
    known = await login(client, "review-login", "test-password")
    for _ in range(5):
        await login(client, "review-missing")
    missing = await login(client, "review-missing")
    assert known["code"] == missing["code"] == 10005
    assert known["message"] == missing["message"]
    assert int(await redis.get("login:fail:review-missing")) == 5


def test_a2_trusted_ip_uses_last_hop(monkeypatch):
    from src.core.request_utils import get_client_ip
    request = Request({"type": "http", "client": ("10.0.0.1", 42), "headers": [(b"x-forwarded-for", b"1.2.3.4, 5.6.7.8")]})
    monkeypatch.setattr(get_settings(), "TRUST_PROXY_HEADERS", False)
    assert get_client_ip(request) == "10.0.0.1"
    monkeypatch.setattr(get_settings(), "TRUST_PROXY_HEADERS", True)
    assert get_client_ip(request) == "5.6.7.8"


@pytest.mark.asyncio(loop_scope="session")
async def test_a3_login_csv_and_rate_limited_audit(client):
    admin = await add_user("review-admin", superuser=True)
    formula = '=HYPERLINK("http://x","y")'
    await login(client, formula)
    response = await client.get("/api/v1/audit-logs/export", headers={"Authorization": f"Bearer {token_for(admin)}"})
    rows = list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
    assert any(row[4] == "'" + formula for row in rows[1:])
    await redis.set("login:ip:127.0.0.1", "20", ex=60)
    await login(client, "x" * 200)
    async with AsyncSessionLocal() as db:
        logs = (await db.scalars(select(AuditLog))).all()
        assert all(len(log.resource_name or "") <= 100 for log in logs)
        assert len([log for log in logs if log.action == "login_failed"]) == 1


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_a3_csv_safe(prefix):
    from src.core.csv_utils import csv_safe
    assert csv_safe(prefix + "formula") == "'" + prefix + "formula"
    assert csv_safe(123) == 123


@pytest.mark.asyncio(loop_scope="session")
async def test_a4_invalidates_only_after_commit_and_discards_on_rollback():
    from src.modules.user.service import UserService
    user = await add_user("review-cache")
    await redis.set(f"perm:user:{user.id}", "old-permissions")
    async with AsyncSessionLocal() as db:
        await UserService(db).assign_roles(user.id, [])
        assert await redis.get(f"perm:user:{user.id}") == "old-permissions"
        # 模拟提交前的并发读把旧权限重新放入缓存。
        await redis.set(f"perm:user:{user.id}", "old-permissions")
        await db.commit()
        assert await redis.get(f"perm:user:{user.id}") is None
    async with AsyncSessionLocal() as db:
        await UserService(db).assign_roles(user.id, [])
        await db.rollback()
        await redis.set(f"perm:user:{user.id}", "unchanged")
        await db.commit()
        assert await redis.get(f"perm:user:{user.id}") == "unchanged"


@pytest.mark.asyncio(loop_scope="session")
async def test_a5_delete_self_last_admin_and_other_user(client):
    actor = await add_user("review-deleter", permissions=["user:delete"])
    last = await add_user("review-last", superuser=True)
    other = await add_user("review-other")
    headers = {"Authorization": f"Bearer {token_for(actor)}"}
    for uid in (actor.id, last.id):
        result = (await client.delete(f"/api/v1/users/{uid}", headers=headers)).json()
        assert result["code"] != 200
    await redis.set(f"perm:user:{other.id}", "old")
    assert (await client.delete(f"/api/v1/users/{other.id}", headers=headers)).json()["code"] == 200
    assert not await redis.exists(f"perm:user:{other.id}")
    response = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token_for(other)}"})
    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_a5b_calculator_limits_and_event_loop(monkeypatch):
    from src.modules.tool.builtins.calculator import calculate
    from src.modules.tool.executor import execute_tool
    from test.test_tool_upgrade import builtin
    for expression in ("((9**100)**100)**100", "(((9**100)**100)**100)**10", "+".join(["1"] * 110)):
        started = time.perf_counter()
        with pytest.raises(ValueError):
            calculate(expression)
        assert time.perf_counter() - started < 0.5
    assert calculate("2**100") == str(2**100)
    assert calculate("(1+2)*3") == "9"
    assert calculate("10/4") == "2.5"
    def slow(_):
        time.sleep(1.2)
        return "9"
    monkeypatch.setattr("src.modules.tool.builtins.calculator.calculate", slow)
    task = asyncio.create_task(execute_tool(builtin("calculator"), {"expression": "1+2"}))
    started = time.perf_counter()
    await asyncio.sleep(0.02)
    assert time.perf_counter() - started < 0.5
    result = await task
    assert not result.success and "超时" in result.error


@pytest.mark.asyncio(loop_scope="session")
async def test_a6_missing_user_hash_and_captcha_limit(client, monkeypatch):
    verify = __import__("unittest.mock", fromlist=["Mock"]).Mock(return_value=False)
    monkeypatch.setattr("src.modules.auth.service.verify_password", verify)
    await login(client, "missing-user")
    assert verify.call_count == 1
    for _ in range(30):
        assert (await client.get("/api/v1/captcha")).json()["code"] == 200
    assert (await client.get("/api/v1/captcha")).json()["code"] == 429


@pytest.mark.asyncio(loop_scope="session")
async def test_a6_cgnat_rejected():
    from src.modules.tool.executor import _validate_url
    with pytest.raises(ValueError, match="内网"):
        await _validate_url("http://100.64.0.1/path")


@pytest.mark.asyncio(loop_scope="session")
async def test_a3_conversation_csv_escapes_title(client):
    from src.modules.agent.model import Agent
    from src.modules.conversation.model import Conversation
    admin = await add_user("review-exporter", superuser=True)
    async with AsyncSessionLocal() as db:
        agent = Agent(name="=malicious-agent", type="conversation", config={})
        db.add(agent)
        await db.flush()
        db.add(Conversation(agent_id=agent.id, agent_name=agent.name, agent_version="v1", title="@malicious-title", user_id=admin.id, source="debug", status="completed", tags=[]))
        await db.commit()
    response = await client.post("/api/v1/conversations/export", json={}, headers={"Authorization": f"Bearer {token_for(admin)}"})
    rows = list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
    assert rows[1][1] == "'@malicious-title"
    assert rows[1][2] == "'=malicious-agent"


@pytest.mark.asyncio(loop_scope="session")
async def test_a3_attempted_username_is_truncated(client):
    await login(client, "x" * 200)
    async with AsyncSessionLocal() as db:
        row = await db.scalar(select(AuditLog).where(AuditLog.action == "login_failed"))
        assert row.resource_name == "x" * 100
        assert row.username is None
