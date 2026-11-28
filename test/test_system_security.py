import hashlib
import re

import pytest


def test_api_key_generation_stores_only_sha256_digest():
    from src.modules.api_key.service import generate_api_key, hash_api_key

    key = generate_api_key()
    assert re.fullmatch(r"cg_live_[A-Za-z0-9_-]{43}", key)
    assert hash_api_key(key) == hashlib.sha256(key.encode()).hexdigest()
    assert hash_api_key(key) != key


def test_system_setting_definitions_are_allowlisted_and_validate_ranges():
    from src.modules.system_settings.service import (
        SETTING_DEFINITIONS,
        validate_settings,
    )

    assert validate_settings({"monthly_budget_cny": 250, "site_name": "辰光"}) == {
        "monthly_budget_cny": 250,
        "site_name": "辰光",
    }
    with pytest.raises(ValueError):
        validate_settings({"DB_PASSWORD": "changed"})
    with pytest.raises(ValueError):
        validate_settings({"monthly_budget_cny": -1})
    assert "jwt_secret_key" not in SETTING_DEFINITIONS


@pytest.mark.asyncio(loop_scope="session")
async def test_permission_cache_hit_and_password_version_revokes_old_token():
    from src.core.deps import get_current_user, require_permission
    from src.infra.database import AsyncSessionLocal
    from src.infra.redis_cache import get_redis_client
    from src.modules.permission.model import Permission
    from src.modules.role.model import Role
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    async with AsyncSessionLocal() as db:
        permission = Permission(code="test:permission", name="test")
        role = Role(code="test-cache-role", name="test")
        user = User(
            username="permission-cache-user",
            email="permission-cache@example.com",
            hashed_password="x",
        )
        role.permissions = [permission]
        user.roles = [role]
        db.add(user)
        await db.commit()
        user_id = user.id
    token = encode_jwt({"sub": str(user_id), "pwd_v": 0})
    redis = await get_redis_client()
    await redis.delete(f"perm:user:{user_id}")
    async with AsyncSessionLocal() as db:
        current = await get_current_user(token, db)
        assert current.id == user_id
        await require_permission("test:permission")(current)
    cached = await redis.get(f"perm:user:{user_id}")
    assert "test:permission" in cached
    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_id)
        user.password_version = 1
        await db.commit()
    async with AsyncSessionLocal() as db:
        with pytest.raises(Exception, match="登录状态已失效"):
            await get_current_user(token, db)


@pytest.mark.asyncio(loop_scope="session")
async def test_disabled_and_expired_api_keys_are_rejected():
    from datetime import datetime, timedelta, timezone

    from src.infra.database import AsyncSessionLocal
    from src.modules.api_key.service import create_api_key, validate_api_key
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="api-key-owner",
            email="api-key-owner@example.com",
            hashed_password="x",
        )
        db.add(user)
        await db.commit()
        user_id = user.id
    async with AsyncSessionLocal() as db:
        key, secret = await create_api_key(
            db,
            name="security-test",
            agent_ids=[],
            rate_limit_per_minute=60,
            expires_in_days=None,
            created_by=user_id,
        )
        assert (
            key.key_hash != secret
            and key.key_hash
            == __import__("hashlib").sha256(secret.encode()).hexdigest()
        )
        await validate_api_key(db, secret)
        key.status = "disabled"
        await db.commit()
        with pytest.raises(Exception):
            await validate_api_key(db, secret)
        key.status = "active"
        key.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            seconds=1
        )
        await db.commit()
        with pytest.raises(Exception):
            await validate_api_key(db, secret)


def test_all_mutating_api_routes_are_audited_or_explicitly_excluded():
    from fastapi.routing import APIRoute

    from src.main import app
    from src.modules.audit.service import AUDIT_EXCLUDED_SUFFIXES

    missing = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not (route.methods or set()).intersection(
            {"POST", "PUT", "PATCH", "DELETE"}
        ):
            continue
        if any(route.path.endswith(suffix) for suffix in AUDIT_EXCLUDED_SUFFIXES):
            continue
        if not getattr(route.endpoint, "__audit_wrapped__", False):
            missing.append(f"{','.join(route.methods)} {route.path}")
    assert missing == []


@pytest.mark.asyncio(loop_scope="session")
async def test_alert_evaluation_honors_samples_cooldown_and_resolves(client):
    from datetime import datetime, timezone
    from decimal import Decimal

    from sqlalchemy import select

    from src.infra.database import AsyncSessionLocal
    from src.modules.alert.model import AlertEvent, AlertRule
    from src.modules.alert.service import evaluate_alert_rules
    from src.modules.usage.model import LLMUsageLog

    async with AsyncSessionLocal() as db:
        rule = AlertRule(
            name="test error threshold",
            metric="error_rate",
            operator="gt",
            threshold=Decimal("20"),
            window_minutes=30,
            min_samples=2,
            severity="warning",
            enabled=True,
            cooldown_minutes=60,
        )
        db.add(rule)
        await db.flush()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add_all(
            [
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_name="test-alert",
                    status="error",
                    created_at=now,
                ),
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_name="test-alert",
                    status="success",
                    created_at=now,
                ),
            ]
        )
        await db.commit()
        rule_id = rule.id
        await evaluate_alert_rules(db)
        event = await db.scalar(select(AlertEvent).where(AlertEvent.rule_id == rule_id))
        assert (
            event is not None and event.status == "firing" and event.metric_value == 50
        )
        await evaluate_alert_rules(db)
        assert (
            await db.scalar(
                select(__import__("sqlalchemy").func.count(AlertEvent.id)).where(
                    AlertEvent.rule_id == rule_id
                )
            )
            == 1
        )
        logs = (
            await db.scalars(
                select(LLMUsageLog).where(LLMUsageLog.model_name == "test-alert")
            )
        ).all()
        for row in logs:
            row.status = "success"
        await db.commit()
        await evaluate_alert_rules(db)
        await db.refresh(event)
        assert event.status == "resolved"


@pytest.mark.asyncio(loop_scope="session")
async def test_system_settings_are_cached_and_api_rejects_unknown_keys(client):
    from src.infra.database import AsyncSessionLocal
    from src.infra.redis_cache import get_redis_client
    from src.modules.system_settings.service import get_effective_values
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    async with AsyncSessionLocal() as db:
        user = User(
            username="settings-admin",
            email="settings-admin@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        db.add(user)
        await db.commit()
        user_id = user.id
    token = encode_jwt({"sub": str(user_id)})
    headers = {"Authorization": f"Bearer {token}"}
    redis = await get_redis_client()
    await redis.delete("system:settings:values")
    async with AsyncSessionLocal() as db:
        await get_effective_values(db, redis)
        await redis.set("system:settings:values", '{"site_name":"cached-name"}', ex=60)
        assert (await get_effective_values(db, redis))["site_name"] == "cached-name"
    bad = await client.put(
        "/api/v1/settings", headers=headers, json={"DB_PASSWORD": "no"}
    )
    good = await client.put(
        "/api/v1/settings", headers=headers, json={"site_name": "Task 07 Test"}
    )
    assert bad.json()["code"] == 400 and good.status_code == 200
    assert (await client.get("/api/v1/settings/public")).json()["data"][
        "site_name"
    ] == "Task 07 Test"


@pytest.mark.asyncio(loop_scope="session")
async def test_demo_cost_alert_uses_ten_percent_of_monthly_budget():
    from decimal import Decimal

    from sqlalchemy import select

    from scripts.seed_demo import seed_alert_rules
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal
    from src.modules.alert.model import AlertRule

    await seed_alert_rules()
    async with AsyncSessionLocal() as db:
        rule = await db.scalar(
            select(AlertRule).where(AlertRule.name == "当日费用超过月预算十分之一")
        )
    assert rule is not None
    assert rule.threshold == Decimal(str(get_settings().MONTHLY_BUDGET_CNY * 0.1))


@pytest.mark.asyncio(loop_scope="session")
async def test_login_lock_uses_system_setting_threshold_and_duration():
    from src.infra.redis_cache import get_redis_client
    from src.modules.auth.service import AuthService

    service = AuthService(None, await get_redis_client())
    key = "login:fail:configured-lock-test"
    await service.captcha_svc.redis.delete(key)
    await service._login_failed(key, max_failures=3, lock_minutes=7)
    assert await service.captcha_svc.redis.ttl(key) > 0
    await service._login_failed(key, max_failures=3, lock_minutes=7)
    await service._login_failed(key, max_failures=3, lock_minutes=7)
    assert await service.captcha_svc.redis.ttl(key) > 6 * 60
    await service.captcha_svc.redis.delete(key)


@pytest.mark.asyncio(loop_scope="session")
async def test_production_debug_configuration_is_rejected(monkeypatch):
    from src.core.config import get_settings
    from src.main import lifespan

    settings = get_settings()
    monkeypatch.setattr(settings, "APP_ENV", "prod")
    monkeypatch.setattr(settings, "APP_DEBUG", True)
    with pytest.raises(RuntimeError, match="APP_ENV=prod.*APP_DEBUG=false"):
        async with lifespan(None):
            pass
    monkeypatch.setattr(settings, "APP_DEBUG", False)
    monkeypatch.setattr(settings, "LLM_FAKE_MODE", True)
    with pytest.raises(RuntimeError, match="禁止设置 LLM_FAKE_MODE"):
        async with lifespan(None):
            pass


@pytest.mark.asyncio(loop_scope="session")
async def test_fake_embedding_mode_returns_deterministic_vectors_without_network(
    monkeypatch,
):
    from src.core.config import get_settings
    from src.infra.embedding_client import embed_texts
    from src.modules.usage.service import UsageContext

    monkeypatch.setattr(get_settings(), "LLM_FAKE_MODE", True)
    first = await embed_texts(
        ["隔离测试文本"],
        source="test",
        usage_context=UsageContext(source="test"),
        dimensions=24,
    )
    second = await embed_texts(
        ["隔离测试文本"],
        source="test",
        usage_context=UsageContext(source="test"),
        dimensions=24,
    )
    assert first.vectors == second.vectors
    assert len(first.vectors[0]) == 24
    assert first.usage_estimated is True


@pytest.mark.asyncio(loop_scope="session")
async def test_open_api_rejects_jwt_authentication(client):
    from src.utils.jwt_utils import encode_jwt

    response = await client.post(
        "/api/v1/open/agents/999/chat",
        headers={"Authorization": f"Bearer {encode_jwt({'sub': '1'})}"},
        json={"message": "hello"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_open_api_stream_filters_internal_events_scopes_keys_and_limits(
    client, monkeypatch
):
    from types import SimpleNamespace

    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent, AgentVersion
    from src.modules.api_key.service import create_api_key
    from src.modules.conversation.model import Conversation
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        owner = User(
            username="open-api-owner",
            email="open-api-owner@example.com",
            hashed_password="x",
        )
        agent = Agent(
            name="Open API test", type="conversation", status="active", config={}
        )
        db.add_all([owner, agent])
        await db.flush()
        db.add(
            AgentVersion(agent_id=agent.id, version="v1", config={}, is_current=True)
        )
        first, first_secret = await create_api_key(
            db,
            name="scoped",
            agent_ids=[agent.id],
            rate_limit_per_minute=2,
            expires_in_days=None,
            created_by=owner.id,
        )
        second, second_secret = await create_api_key(
            db,
            name="other",
            agent_ids=[],
            rate_limit_per_minute=2,
            expires_in_days=None,
            created_by=owner.id,
        )
        owned = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=None,
            api_key_id=first.id,
            source="api",
            title="owned",
        )
        db.add(owned)
        await db.commit()
        agent_id, owned_id = agent.id, owned.id

    monkeypatch.setattr(
        "src.modules.api_key.api.prepare_agent_chat",
        lambda *args, **kwargs: _resolved(
            SimpleNamespace(conversation_id=owned_id, user_message_id=1)
        ),
    )

    async def fake_stream(context, message):
        yield 'event: retrieval\ndata: {"secret":"internal"}\n\n'
        yield 'event: token\ndata: {"delta":"hello"}\n\n'
        yield 'event: done\ndata: {"message_id":2,"total_tokens":3,"latency_ms":4}\n\n'

    monkeypatch.setattr("src.modules.api_key.api.stream_agent_chat", fake_stream)
    headers = {"Authorization": f"Bearer {first_secret}"}
    complete = await client.post(
        f"/api/v1/open/agents/{agent_id}/chat",
        headers=headers,
        json={"message": "hi", "stream": False},
    )
    assert complete.status_code == 200 and complete.json()["content"] == "hello"
    streaming = await client.post(
        f"/api/v1/open/agents/{agent_id}/chat",
        headers=headers,
        json={"message": "hi", "stream": True},
    )
    assert (
        streaming.status_code == 200
        and "event: token" in streaming.text
        and "retrieval" not in streaming.text
    )
    limited = await client.post(
        f"/api/v1/open/agents/{agent_id}/chat",
        headers=headers,
        json={"message": "hi", "stream": False},
    )
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    cross_key = await client.post(
        f"/api/v1/open/agents/{agent_id}/chat",
        headers={"Authorization": f"Bearer {second_secret}"},
        json={"message": "hi", "conversation_id": owned_id},
    )
    assert cross_key.status_code == 404
    management = await client.get(
        "/api/v1/api-keys", headers={"Authorization": f"Bearer {first_secret}"}
    )
    assert management.status_code == 401


async def _resolved(value):
    return value
