import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import insert

from src.infra.database import AsyncSessionLocal
from src.modules.agent.model import Agent
from src.modules.conversation.model import Conversation, Message
from src.modules.usage.model import LLMUsageLog
from test.test_security import add_user, token_for


@pytest.mark.asyncio(loop_scope="session")
async def test_f1_recent_failure_time_is_latest_actual_timestamp():
    from src.modules.analytics.dashboard_api import recent_alerts

    when = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    async with AsyncSessionLocal() as db:
        db.add(
            LLMUsageLog(
                source="model_test",
                kind="chat",
                model_name="test",
                status="error",
                error_type="timeout",
                created_at=when,
            )
        )
        db.add(
            LLMUsageLog(
                source="model_test",
                kind="chat",
                model_name="test",
                status="cancelled",
                error_type="timeout",
            )
        )
        await db.commit()
        result = (await recent_alerts(db)).data
        assert abs((result[0]["time"] - when).total_seconds()) < 1
        assert "1 次" in result[0]["message"]


@pytest.mark.asyncio(loop_scope="session")
async def test_f2_non_agent_and_embedding_not_in_top_agents():
    from src.modules.analytics.api import _usage
    from src.modules.analytics.dashboard_api import top_agents

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        agent = Agent(name="真实助手", type="conversation", config={})
        db.add(agent)
        await db.flush()
        db.add_all(
            [
                LLMUsageLog(
                    source="model_test",
                    kind="chat",
                    model_name="model",
                    status="success",
                ),
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_name="model",
                    status="success",
                    agent_id=agent.id,
                ),
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_name="model",
                    status="success",
                    agent_id=999999,
                ),
                LLMUsageLog(
                    source="embedding_query",
                    kind="embedding",
                    model_name="embed-model",
                    status="success",
                ),
            ]
        )
        await db.commit()
        result = await _usage(db, today, today)
        assert [item["agent_name"] for item in result["by_agent"]] == [
            "真实助手",
            "已删除 Agent",
            "非 Agent 调用（模型测试、向量化）",
        ]
        assert any(
            item["model_name"] == "embed-model（向量化）" for item in result["by_model"]
        )
        assert all(item["agent_id"] for item in (await top_agents(10, db)).data)


@pytest.mark.asyncio(loop_scope="session")
async def test_f3_evaluation_sql_aggregates_and_bounded_recent_dislikes(monkeypatch):
    from src.modules.analytics.api import evaluation
    from src.modules.analytics.dashboard_api import resource_usage

    async with AsyncSessionLocal() as db:
        agent = Agent(name="evaluate", type="conversation", config={})
        db.add(agent)
        await db.flush()
        conv = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            source="debug",
            title="t",
            tags=["tag", "tag"],
            satisfaction="positive",
        )
        db.add(conv)
        await db.flush()
        await db.execute(
            insert(Message),
            [
                {
                    "conversation_id": conv.id,
                    "role": "assistant",
                    "content": "x" * 1000,
                    "status": "success" if i % 5 else "error",
                    "feedback": "like" if i % 2 else "dislike",
                    "latency_ms": 10,
                }
                for i in range(5000)
            ],
        )
        await db.commit()
        statements = []
        original = db.execute

        async def capture(query, *args, **kwargs):
            statements.append(str(query))
            return await original(query, *args, **kwargs)

        monkeypatch.setattr(db, "execute", capture)
        started = time.monotonic()
        result = (await evaluation(None, None, "today", None, None, db)).data
        assert time.monotonic() - started < 3
        assert result["overview"]["feedback_count"] == 5000
        assert result["overview"]["like_rate"] == 0.5
        assert result["overview"]["error_rate"] == 0.2
        assert result["overview"]["avg_latency_ms"] == 10
        assert result["top_tags"] == [{"tag": "tag", "count": 1}]
        assert len(result["recent_dislikes"]) == 10 and all(
            len(x["content_preview"]) == 100 for x in result["recent_dislikes"]
        )
        assert any("left(" in sql.lower() and "LIMIT" in sql for sql in statements)
        resources = (await resource_usage(db)).data
        assert all(
            "percentage" not in item and "total" not in item
            for item in resources
            if item["unit"] != "CNY"
        )


@pytest.mark.parametrize(
    "change",
    [
        {"metric": "invalid"},
        {"operator": "invalid"},
        {"severity": "invalid"},
        {"threshold": 101},
        {"threshold": -1},
        {"metric": "avg_latency_ms", "threshold": 0},
        {"threshold": "100000000000000000000"},
        {"scope_agent_id": 999999},
    ],
)
@pytest.mark.asyncio(loop_scope="session")
async def test_f6_invalid_alert_rule_returns_client_error(client, change):
    user = await add_user("alert-invalid", superuser=True)
    response = await client.post(
        "/api/v1/alert-rules",
        headers={"Authorization": f"Bearer {token_for(user)}"},
        json={
            "name": "rule",
            "metric": "error_rate",
            "operator": "gt",
            "threshold": 50,
            **change,
        },
    )
    assert response.status_code in {200, 400, 422}
    assert response.status_code == 422 or 400 <= response.json()["code"] < 500


@pytest.mark.parametrize(
    "resource", ["model", "provider", "knowledge", "tool", "prompt"]
)
@pytest.mark.asyncio(loop_scope="session")
async def test_f4_referenced_resources_reject_then_unreferenced_delete(
    client, resource
):
    from src.modules.knowledge.model import KnowledgeBase
    from src.modules.model.model import LLMModel
    from src.modules.prompt.model import Prompt
    from src.modules.provider.model import ModelProvider
    from src.modules.tool.model import Tool

    user = await add_user("delete-owner", superuser=True)
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="provider", type="custom", endpoint="https://8.8.8.8"
        )
        db.add(provider)
        await db.flush()
        model = LLMModel(name="model", model_id="model", provider_id=provider.id)
        kb = KnowledgeBase(name="kb")
        tool = Tool(name="tool", type="http_api", status="disabled")
        prompt = Prompt(name="prompt", content="content")
        db.add_all([model, kb, tool, prompt])
        await db.flush()
        agent = Agent(
            name="保护中的助手",
            type="conversation",
            model_id=model.id,
            config={
                "knowledge_base_ids": [kb.id],
                "tool_ids": [tool.id],
                "prompt_id": prompt.id,
            },
        )
        db.add(agent)
        await db.commit()
        agent_id = agent.id
        item = {
            "model": model,
            "provider": provider,
            "knowledge": kb,
            "tool": tool,
            "prompt": prompt,
        }[resource]
        rid = item.id
        table = type(item)
    plural = {
        "model": "models",
        "provider": "providers",
        "knowledge": "knowledge-bases",
        "tool": "tools",
        "prompt": "prompts",
    }[resource]
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    result = (await client.delete(f"/api/v1/{plural}/{rid}", headers=headers)).json()
    assert result["code"] != 200 and "保护中的助手" in result["message"]
    async with AsyncSessionLocal() as db:
        agent = await db.get(Agent, agent_id)
        agent.model_id = None
        agent.config = {}
        await db.commit()
    result = (await client.delete(f"/api/v1/{plural}/{rid}", headers=headers)).json()
    assert result["code"] == 200, result
    async with AsyncSessionLocal() as db:
        assert await db.get(table, rid) is None


@pytest.mark.asyncio(loop_scope="session")
async def test_f4_agent_rule_requires_force_confirmation(client):
    from src.modules.alert.model import AlertRule

    user = await add_user("force-owner", superuser=True)
    async with AsyncSessionLocal() as db:
        agent = Agent(name="scoped", type="conversation", config={})
        db.add(agent)
        await db.flush()
        rule = AlertRule(
            name="scoped rule",
            scope_agent_id=agent.id,
            metric="cost_daily",
            operator="gt",
            threshold=1,
        )
        db.add(rule)
        await db.commit()
        aid, rid = agent.id, rule.id
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    result = (await client.delete(f"/api/v1/agents/{aid}", headers=headers)).json()
    assert result["code"] != 200 and "scoped rule" in result["message"]
    result = (
        await client.delete(f"/api/v1/agents/{aid}?force=true", headers=headers)
    ).json()
    assert result["code"] == 200
    async with AsyncSessionLocal() as db:
        assert await db.get(AlertRule, rid) is None


@pytest.mark.asyncio(loop_scope="session")
async def test_f7_migration_runner_waits_for_owner_and_refuses_timeout():
    import asyncio
    from unittest.mock import Mock

    from sqlalchemy import text

    from scripts.migrate import migrate
    from src.infra.database import engine

    runner = Mock()
    async with engine.connect() as owner:
        assert await owner.scalar(text("SELECT GET_LOCK('chenguang_migrate', 0)")) == 1
        await owner.commit()
        try:
            with pytest.raises(RuntimeError):
                await migrate(timeout=0, runner=runner)
            runner.assert_not_called()
            task = asyncio.create_task(migrate(timeout=2, runner=runner))
            await asyncio.sleep(0.1)
            assert not task.done()
        finally:
            await owner.execute(text("SELECT RELEASE_LOCK('chenguang_migrate')"))
        await task
    runner.assert_called_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_f11_expired_filter_paginates_before_limit(client):
    from src.modules.api_key.model import ApiKey

    user = await add_user("key-pages", superuser=True)
    async with AsyncSessionLocal() as db:
        db.add_all(
            [
                ApiKey(
                    name=f"key{i}",
                    key_prefix="cg",
                    key_hash=str(i).zfill(64),
                    agent_ids=[],
                    created_by=user.id,
                    status="active",
                    expires_at=datetime.now(timezone.utc).replace(tzinfo=None)
                    - timedelta(days=1)
                    if i < 3
                    else None,
                )
                for i in range(6)
            ]
        )
        await db.commit()
    response = await client.get(
        "/api/v1/api-keys?status=expired&page=2&page_size=1",
        headers={"Authorization": f"Bearer {token_for(user)}"},
    )
    data = response.json()["data"]
    assert data["total"] == 3 and len(data["items"]) == 1
    assert data["items"][0]["status"] == "expired"


@pytest.mark.asyncio(loop_scope="session")
async def test_f2_cost_keeps_non_agent_after_twenty_agents(monkeypatch):
    import src.modules.analytics.api as api

    async def fake_usage(*args):
        return {
            "by_agent": [
                {"agent_id": i, "agent_name": str(i), "cost": "1", "currency": "CNY",
                 "costs_by_currency": {"CNY": "1"}} for i in range(1, 21)
            ]
            + [
                {
                    "agent_id": None,
                    "agent_name": "非 Agent 调用（模型测试、向量化）",
                    "cost": "2",
                    "currency": "CNY",
                    "costs_by_currency": {"CNY": "2"},
                }
            ]
        }

    monkeypatch.setattr(api, "_usage", fake_usage)
    async with AsyncSessionLocal() as db:
        result = (await api.cost(None, None, "today", None, None, db)).data
        assert len(result["by_agent"]) == 21
        assert result["by_agent"][-1]["agent_id"] is None


@pytest.mark.asyncio(loop_scope="session")
async def test_f3_small_dataset_matches_manual_metrics_and_empty_agent():
    from src.modules.analytics.api import evaluation

    async with AsyncSessionLocal() as db:
        agents = [
            Agent(name=name, type="conversation", config={})
            for name in ["有消息", "空会话"]
        ]
        db.add_all(agents)
        await db.flush()
        convs = [
            Conversation(
                agent_id=a.id,
                agent_name=a.name,
                agent_version="v1",
                source="debug",
                title="t",
                tags=["a"],
                satisfaction="positive" if i == 0 else None,
            )
            for i, a in enumerate(agents)
        ]
        db.add_all(convs)
        await db.flush()
        db.add_all(
            [
                Message(
                    conversation_id=convs[0].id,
                    role="assistant",
                    content="ok",
                    status=status,
                    feedback=feedback,
                    latency_ms=latency,
                )
                for status, feedback, latency in [
                    ("success", "like", 100),
                    ("error", "dislike", 300),
                    ("cancelled", None, 0),
                ]
            ]
        )
        db.add(
            Message(
                conversation_id=convs[1].id,
                role="user",
                content="仅用户消息",
                status="success",
            )
        )
        await db.commit()
        result = (await evaluation(None, None, "today", None, None, db)).data
        assert result["overview"] == {
            "feedback_count": 2,
            "like_rate": 0.5,
            "dislike_rate": 0.5,
            "annotated_conversation_count": 1,
            "annotation_coverage": 0.5,
            "error_rate": 0.5,
            "avg_latency_ms": 200,
        }
        assert len(result["by_agent"]) == 2
        empty = result["by_agent"][1]
        assert empty["agent_name"] == "空会话"
        assert empty["feedback_count"] == 0 and empty["error_rate"] == 0
        assert result["top_tags"] == [{"tag": "a", "count": 2}]
