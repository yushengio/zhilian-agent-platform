import re
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.infra.redis_cache import _redis_client as redis
from test.test_security import add_user, token_for


def scan_times(value, path=""):
    if isinstance(value, dict):
        for key, child in value.items():
            scan_times(child, f"{path}.{key}")
    elif isinstance(value, list):
        for child in value:
            scan_times(child, path)
    elif isinstance(value, str) and re.match(
        r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", value
    ):
        assert value.endswith(("Z", "+00:00")), (path, value)


@pytest.mark.asyncio(loop_scope="session")
async def test_c1_all_list_and_detail_times_are_utc(client):
    from src.modules.agent.model import Agent
    from src.modules.alert.model import AlertEvent
    from src.modules.audit.model import AuditLog
    from src.modules.conversation.model import Conversation, Message
    from src.modules.knowledge.model import Document, KnowledgeBase

    user = await add_user("review-time", superuser=True)
    async with AsyncSessionLocal() as db:
        agent = Agent(name="time agent", type="conversation", config={})
        kb = KnowledgeBase(name="time kb")
        db.add_all([agent, kb])
        await db.flush()
        conv = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=user.id,
            source="debug",
            title="time",
            status="completed",
            last_message_at=datetime.now(timezone.utc).replace(tzinfo=None),
            tags=[],
        )
        db.add(conv)
        await db.flush()
        msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content="answer",
            status="error",
            feedback="dislike",
            trace=[
                {"event": "usage", "timestamp": "2026-11-29T08:28:11", "model": "test"}
            ],
        )
        db.add_all(
            [
                msg,
                AuditLog(action="test", module="test", username=user.username),
                AlertEvent(
                    rule_name="time",
                    severity="warning",
                    metric_value=1,
                    threshold=0,
                    message="time",
                    status="firing",
                ),
                Document(
                    knowledge_base_id=kb.id,
                    file_name="failed.txt",
                    file_type="txt",
                    status="failed",
                ),
            ]
        )
        await db.commit()
        cid, mid = conv.id, msg.id
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    response = await client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={"name": "time", "agent_ids": [], "expires_in_days": 3},
    )
    assert response.json()["code"] == 200
    scan_times(response.json())
    paths = [
        "/conversations",
        "/api-keys",
        "/audit-logs",
        "/alert-events",
        "/users",
        "/agents",
        "/knowledge-bases",
        "/prompts",
        "/roles",
        "/permissions",
        "/models",
        "/providers",
        "/dashboard/recent-alerts",
        "/analytics/evaluation",
        f"/conversations/{cid}",
        f"/messages/{mid}/trace",
    ]
    for path in paths:
        response = await client.get("/api/v1" + path, headers=headers)
        assert response.status_code == 200, path
        assert response.json()["code"] == 200, (path, response.json())
        scan_times(response.json(), path)


@pytest.mark.asyncio(loop_scope="session")
async def test_c2_default_model_and_jwt_are_database_driven(client):
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.system_settings.model import SystemSetting
    from src.modules.system_settings.service import get_effective_values
    from src.utils.jwt_utils import verify_jwt
    from test.test_review_a import login

    user = await add_user("review-settings", superuser=True)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    original = get_settings().JWT_EXPIRE_MINUTES
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="settings provider",
            type="deepseek",
            endpoint="https://example.invalid",
            api_key=None,
        )
        db.add(provider)
        await db.flush()
        model = LLMModel(
            name="first",
            model_id="review-first",
            provider_id=provider.id,
            capabilities="streaming",
            context_length=1000,
            input_price=0,
            output_price=0,
        )
        second = LLMModel(
            name="second",
            model_id="review-second",
            provider_id=provider.id,
            capabilities="streaming",
            context_length=1000,
            input_price=0,
            output_price=0,
        )
        db.add_all([model, second])
        await db.commit()
        mid, second_id = model.id, second.id
    response = await client.put(
        "/api/v1/settings",
        headers=headers,
        json={"default_model_id": mid, "jwt_expire_minutes": 7},
    )
    assert response.json()["code"] == 200
    assert get_settings().JWT_EXPIRE_MINUTES == original
    async with AsyncSessionLocal() as db:
        assert (await db.get(LLMModel, mid)).is_default
        assert (
            await db.scalar(
                select(SystemSetting).where(SystemSetting.key == "default_model_id")
            )
            is None
        )
    result = await login(client, user.username, "test-password")
    claims = verify_jwt(result["data"]["access_token"])
    assert claims["exp"] - claims["iat"] == 7 * 60
    response = await client.put(
        f"/api/v1/models/{second_id}", headers=headers, json={"is_default": True}
    )
    assert response.json()["code"] == 200
    async with AsyncSessionLocal() as db:
        assert (await get_effective_values(db, redis))["default_model_id"] == second_id


@pytest.mark.asyncio(loop_scope="session")
async def test_c2_audit_retention_and_upload_limit_use_database(client, monkeypatch):
    from src.core.exceptions import BizException
    from src.modules.audit.model import AuditLog
    from src.modules.audit.service import purge_expired_audit_logs
    from src.modules.knowledge.service import KnowledgeService
    from test.test_knowledge_rag import _create_kb_document

    user = await add_user("review-retention", superuser=True)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    assert (
        await client.put(
            "/api/v1/settings",
            headers=headers,
            json={"audit_retention_days": 1, "kb_max_file_mb": 1},
        )
    ).json()["code"] == 200
    async with AsyncSessionLocal() as db:
        old = AuditLog(
            action="old",
            module="test",
            created_at=datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(days=2),
        )
        db.add(old)
        await db.commit()
        old_id = old.id
    await purge_expired_audit_logs()
    async with AsyncSessionLocal() as db:
        assert await db.get(AuditLog, old_id) is None
        kb, _ = await _create_kb_document(db)
        with pytest.raises(BizException):
            await KnowledgeService(db).upload_document(
                kb.id, "large.txt", "text/plain", b"x" * (1024 * 1024 + 1), "test", None
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_c4_backfills_gap_and_bounded_to_366_days(monkeypatch):
    from src.modules.analytics import service
    from src.modules.analytics.model import UsageDailyStat

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        db.add(
            UsageDailyStat(
                stat_date=today - timedelta(days=5),
                source="test",
                kind="chat",
                agent_id=0,
                model_id=0,
                user_id=0,
                model_name="test",
            )
        )
        await db.commit()
    rebuild = AsyncMock()
    monkeypatch.setattr(service, "rebuild_daily_stats", rebuild)
    await service.refresh_daily_stats()
    assert rebuild.call_args.args[:2] == (today - timedelta(days=5), today)
    async with AsyncSessionLocal() as db:
        await db.execute(UsageDailyStat.__table__.delete())
        await db.commit()
    await service.refresh_daily_stats()
    assert rebuild.call_args.args[:2] == (today - timedelta(days=365), today)


@pytest.mark.asyncio(loop_scope="session")
async def test_c4_usage_flush_retains_increment_during_commit():
    from src.modules.api_key.model import ApiKey
    from src.modules.api_key.service import flush_usage

    async with AsyncSessionLocal() as db:
        user = await add_user("usage-owner")
        key = ApiKey(
            created_by=user.id,
            name="flush",
            key_hash="f" * 64,
            key_prefix="cg",
            agent_ids=[],
            status="enabled",
            usage_count=0,
        )
        db.add(key)
        await db.commit()
        kid = key.id
    await redis.set(f"apikey:usage:{kid}", 5)

    class IncrementingSession:
        def __init__(self, db):
            self.db = db

        def __getattr__(self, name):
            return getattr(self.db, name)

        async def commit(self):
            await redis.incrby(f"apikey:usage:{kid}", 2)
            await self.db.commit()

    async with AsyncSessionLocal() as db:
        await flush_usage(IncrementingSession(db), redis)
    assert int(await redis.get(f"apikey:usage:{kid}")) == 2
    async with AsyncSessionLocal() as db:
        assert (await db.get(ApiKey, kid)).usage_count == 5


@pytest.mark.asyncio(loop_scope="session")
async def test_c4_rebuild_filter_uses_created_at_index(monkeypatch):
    from sqlalchemy import insert, text

    from src.modules.analytics.service import rebuild_daily_stats
    from src.modules.usage.model import LLMUsageLog

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        await db.execute(
            insert(LLMUsageLog),
            [
                {
                    "source": "index-test",
                    "kind": "chat",
                    "model_name": "test",
                    "status": "success",
                    "created_at": datetime(2025, 1, 1) + timedelta(minutes=i),
                }
                for i in range(1000)
            ],
        )
        db.add(
            LLMUsageLog(
                source="index-test", kind="chat", model_name="test", status="success"
            )
        )
        await db.commit()
        captured = []
        original = db.execute

        async def capture(statement, *args, **kwargs):
            if getattr(statement, "is_insert", False):
                captured.append(
                    str(
                        statement.select.compile(
                            dialect=db.bind.dialect,
                            compile_kwargs={"literal_binds": True},
                        )
                    )
                )
            return await original(statement, *args, **kwargs)

        monkeypatch.setattr(db, "execute", capture)
        await rebuild_daily_stats(today, today, db)
        assert len(captured) == 1
        query = captured[0]
        where = query.split("WHERE", 1)[1].split("GROUP BY", 1)[0]
        assert (
            "date_add" not in where
            and "created_at >=" in where
            and "created_at <" in where
        )
        explain = (await original(text("EXPLAIN " + query))).mappings().all()
        assert any(
            row["key"] == "ix_llm_usage_logs_created_at" and row["type"] == "range"
            for row in explain
        ), explain
        print("EXPLAIN:", [(row["type"], row["key"], row["rows"]) for row in explain])


@pytest.mark.asyncio(loop_scope="session")
async def test_c4_lifespan_cancels_all_background_tasks(monkeypatch):
    import asyncio

    from src import main

    monkeypatch.setattr(main, "ensure_bucket_exists", lambda: None)
    monkeypatch.setattr(
        "src.modules.knowledge.processing.pipeline.recover_pending_documents",
        AsyncMock(return_value=0),
    )
    tasks = []
    original = asyncio.create_task

    def capture(coro, *args, **kwargs):
        task = original(coro, *args, **kwargs)
        tasks.append(task)
        return task

    monkeypatch.setattr(main.asyncio, "create_task", capture)
    async with main.lifespan(main.app):
        pass
    assert len(tasks) == 4
    assert all(task.done() for task in tasks)
