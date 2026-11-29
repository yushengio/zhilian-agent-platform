"""续审证据：xfail 为尚未修复的正确行为断言，--runxfail 可显示原始失败。"""

import asyncio
import json
import os
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import (
    ChatChunk,
    _supported_tools,
    calculate_cost,
    resolve_target,
)
from src.modules.agent.model import Agent
from src.modules.agent.runtime import (
    _trim_history,
    prepare_agent_chat,
    stream_agent_chat,
)
from src.modules.agent.schema import AgentConfigSchema
from src.modules.agent.service import AgentService
from src.modules.conversation.model import Message
from src.modules.knowledge.model import Document, KnowledgeBase, Segment
from src.modules.model.model import LLMModel
from src.modules.provider.model import ModelProvider
from src.modules.tool.model import Tool, ToolCallLog
from src.modules.usage.model import LLMUsageLog
from test.fakes import FakeMilvus
from test.test_security import add_user, token_for

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def resources():
    user = await add_user("review-user", superuser=True)
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="review-provider", type="local", endpoint="http://127.0.0.1:19999/v1"
        )
        db.add(provider)
        await db.flush()
        models = [
            LLMModel(
                name=name,
                model_id=name,
                provider_id=provider.id,
                capabilities="function_call,streaming",
                context_length=128000,
                currency="CNY",
                input_price=Decimal("0.002"),
            )
            for name in ("review-model-a", "review-model-b")
        ]
        db.add_all(models)
        await db.flush()
        agent = Agent(
            name="review-agent",
            type="conversation",
            model_id=models[0].id,
            config=AgentConfigSchema().model_dump(),
        )
        db.add(agent)
        await db.commit()
        return user, agent.id, models[0].id, models[1].id, provider.id


async def prepare(agent_id, user_id, conversation_id=None, use_draft=True):
    async with AsyncSessionLocal() as db:
        return await prepare_agent_chat(
            db,
            agent_id,
            user_id,
            message="next",
            conversation_id=conversation_id,
            use_draft=use_draft,
        )


async def test_history_loaded_from_database_preserves_chronology(monkeypatch):
    user, aid, *_ = await resources()
    first = await prepare(aid, user.id)
    async with AsyncSessionLocal() as db:
        db.add(
            Message(
                conversation_id=first.conversation_id,
                role="assistant",
                content="answer-one",
                status="success",
            )
        )
        await db.commit()
    second = await prepare(aid, user.id, first.conversation_id)
    trimmed = _trim_history(
        second.history,
        20,
        128000,
        {"role": "system", "content": "s"},
        {"role": "user", "content": "next"},
    )
    assert [item["role"] for item in trimmed] == ["user", "assistant"], trimmed


async def test_runtime_dispatches_bound_function_name_and_records_tool_log(monkeypatch):
    user, aid, *_ = await resources()
    async with AsyncSessionLocal() as db:
        tool = Tool(
            name="中文显示名称",
            type="http_api",
            status="enabled",
            config={},
            function_definition={
                "name": "lookup_weather",
                "description": "天气",
                "parameters": {"type": "object"},
            },
        )
        db.add(tool)
        await db.flush()
        agent = await db.get(Agent, aid)
        agent.config = AgentConfigSchema(
            tools_enabled=True, tool_ids=[tool.id]
        ).model_dump()
        await db.commit()
    context = await prepare(aid, user.id)
    calls = 0

    async def model(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            assert kwargs["tools"][0]["function"]["name"] == "lookup_weather"
            yield ChatChunk(
                tool_calls=[
                    {
                        "id": "weather-call",
                        "type": "function",
                        "function": {"name": "lookup_weather", "arguments": "{}"},
                    }
                ],
                done=True,
            )
        else:
            yield ChatChunk(content="answer", done=True)

    from src.modules.tool.executor import ToolExecutionResult

    executor = AsyncMock(return_value=ToolExecutionResult(True, output="sunny"))
    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    monkeypatch.setattr("src.modules.agent.runtime.execute_tool", executor)
    events = [event async for event in stream_agent_chat(context, "next")]
    async with AsyncSessionLocal() as db:
        logs = (await db.scalars(select(ToolCallLog))).all()
    assert executor.await_count == 1 and len(logs) == 1 and logs[0].success, events


async def test_published_agent_model_does_not_follow_unpublished_draft_edit():
    from src.modules.agent.schema import AgentUpdate, PublishRequest, RollbackRequest

    user, aid, model_a, model_b, _ = await resources()
    async with AsyncSessionLocal() as db:
        svc = AgentService(db)
        await svc.publish(aid, PublishRequest())
        await db.commit()
        versions = await svc.get_versions(aid)
        await svc.update_agent(aid, AgentUpdate(model_id=model_b))
        await db.commit()
    published = await prepare(aid, user.id, use_draft=False)
    async with AsyncSessionLocal() as db:
        await AgentService(db).rollback(aid, RollbackRequest(version_id=versions[0].id))
        await db.commit()
        rolled = await db.get(Agent, aid)
        restored_model = rolled.model_id
    assert (published.target.model_db_id, restored_model) == (model_a, model_a)


@pytest.mark.parametrize("kind", ["agents", "prompts"])
async def test_publish_after_rollback_keeps_version_names_unique(client, kind):
    user, aid, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    if kind == "prompts":
        result = (
            await client.post(
                "/api/v1/prompts",
                headers=headers,
                json={"name": "review-prompt", "content": "one"},
            )
        ).json()
        aid = result["data"]["id"]
    base = f"/api/v1/{kind}/{aid}"
    assert (await client.post(base + "/publish", headers=headers, json={})).json()[
        "code"
    ] == 200
    versions = (await client.get(base + "/versions", headers=headers)).json()["data"]
    first_id = versions[0]["id"]
    await client.post(base + "/publish", headers=headers, json={})
    await client.post(
        base + "/rollback", headers=headers, json={"version_id": first_id}
    )
    await client.post(base + "/publish", headers=headers, json={})
    versions = (await client.get(base + "/versions", headers=headers)).json()["data"]
    names = [version["version"] for version in versions]
    assert len(set(names)) == len(names), names


async def test_tool_address_change_does_not_retarget_write_only_credentials(
    client, monkeypatch
):
    user, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    body = {
        "name": "credential-tool",
        "type": "http_api",
        "function_definition": {
            "name": "credential_tool",
            "description": "合成安全测试",
            "parameters": {"type": "object"},
        },
        "config": {
            "url": "https://original.example.test/path",
            "headers": {"Authorization": "synthetic-review-secret"},
        },
    }
    created = (await client.post("/api/v1/tools", headers=headers, json=body)).json()[
        "data"
    ]
    cfg = created["config"]
    cfg["url"] = "https://different.example.test/path"
    updated = (
        await client.put(
            f"/api/v1/tools/{created['id']}", headers=headers, json={"config": cfg}
        )
    ).json()
    assert updated["code"] == 200
    import httpx

    from src.modules.tool import executor

    sent_old_key = []

    def handler(request):
        sent_old_key.append(
            request.headers.get("Authorization") == "synthetic-review-secret"
        )
        return httpx.Response(200, text="ok")

    original_client = httpx.AsyncClient
    monkeypatch.setattr(executor, "_validate_url", AsyncMock())
    monkeypatch.setattr(
        executor.httpx,
        "AsyncClient",
        lambda **kwargs: original_client(
            transport=httpx.MockTransport(handler), **kwargs
        ),
    )
    async with AsyncSessionLocal() as db:
        stored = await db.get(Tool, created["id"])
        await executor.execute_tool(stored, {})
    assert not any(sent_old_key), "合成旧密钥被发送给了新主机；未输出密钥值"


@pytest.mark.xfail(strict=True, reason="R05: 向量化失败分段仍通过旧索引返回新正文")
async def test_failed_segment_edit_is_not_retrieved_through_stale_index(monkeypatch):
    from src.modules.knowledge.retrieval import retrieve
    from src.modules.knowledge.schema import SegmentUpdate
    from src.modules.knowledge.service import KnowledgeService

    fake = FakeMilvus()
    async with AsyncSessionLocal() as db:
        kb = KnowledgeBase(name="stale-index", embedding_dim=4)
        db.add(kb)
        await db.flush()
        doc = Document(
            knowledge_base_id=kb.id,
            file_name="old.txt",
            file_type="txt",
            status="completed",
        )
        db.add(doc)
        await db.flush()
        segment = Segment(
            knowledge_base_id=kb.id,
            document_id=doc.id,
            position=0,
            content="old apples",
            embedding_status="indexed",
        )
        db.add(segment)
        await db.commit()
        kid, sid = kb.id, segment.id
        await fake.upsert_segments(
            kid,
            [
                {
                    "segment_id": sid,
                    "document_id": doc.id,
                    "content": "old apples",
                    "dense": [1, 0, 0, 0],
                }
            ],
        )
        monkeypatch.setattr(
            "src.modules.knowledge.service.embed_texts",
            AsyncMock(side_effect=ValueError("synthetic failure")),
        )
        changed = await KnowledgeService(db).update_segment(
            kid, sid, SegmentUpdate(content="new bananas")
        )
        await db.commit()
        assert changed.embedding_status == "failed"
        monkeypatch.setattr(
            "src.modules.knowledge.retrieval.embed_texts",
            AsyncMock(return_value=SimpleNamespace(vectors=[[1, 0, 0, 0]])),
        )
        monkeypatch.setattr("src.infra.milvus_client.search_dense", fake.search_dense)
        chunks = await retrieve(
            db,
            [kid],
            "old apples",
            strategy="vector",
            top_k=5,
            similarity_threshold=0.9,
            usage_ctx=None,
        )
        assert chunks == [], [(chunk.content, chunk.score) for chunk in chunks]


@pytest.mark.xfail(strict=True, reason="R06: 启动恢复删除仍被其他处理任务持有的锁")
async def test_startup_recovery_does_not_steal_active_document_lock(monkeypatch):
    from src.infra.redis_cache import _redis_client
    from src.modules.knowledge.processing import pipeline

    entered = asyncio.Event()
    duplicated = asyncio.Event()
    release = asyncio.Event()
    count = 0

    async def process(_document_id):
        nonlocal count
        count += 1
        entered.set()
        if count == 2:
            duplicated.set()
        await release.wait()

    async with AsyncSessionLocal() as db:
        kb = KnowledgeBase(name="lock-test")
        db.add(kb)
        await db.flush()
        doc = Document(
            knowledge_base_id=kb.id,
            file_name="lock.txt",
            file_type="txt",
            status="processing",
        )
        db.add(doc)
        await db.commit()
        did = doc.id
    monkeypatch.setattr(pipeline, "_process_document", process)
    active = asyncio.create_task(pipeline.process_document(did))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        assert await _redis_client.exists(f"kb:doc:{did}:lock")
        await pipeline.recover_pending_documents()
        try:
            await asyncio.wait_for(duplicated.wait(), 0.5)
        except TimeoutError:
            pass
    finally:
        release.set()
        await active
        # 等待本次恢复调度的任务完成，避免污染下一用例。
        tasks = [
            task
            for task in asyncio.all_tasks()
            if task is not asyncio.current_task()
            and getattr(task.get_coro(), "__name__", "") == "process_document"
        ]
        await asyncio.gather(*tasks)
    assert count == 1, f"同一文档同时进入处理 {count} 次"


@pytest.mark.xfail(strict=True, reason="R08: 模型编辑表单提交的标识和供应商被静默忽略")
async def test_model_identity_update_is_not_silently_ignored(client):
    user, _, mid, _, _ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="replacement", type="local", endpoint="http://127.0.0.1:19998/v1"
        )
        db.add(provider)
        await db.commit()
        pid = provider.id
    updated = (
        await client.put(
            f"/api/v1/models/{mid}",
            headers=headers,
            json={"model_id": "new-identity", "provider_id": pid},
        )
    ).json()
    assert updated["code"] == 200
    assert (updated["data"]["model_id"], updated["data"]["provider_id"]) == (
        "new-identity",
        pid,
    )


async def test_model_form_tool_capability_reaches_client(client):
    user, _, mid, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    await client.put(
        f"/api/v1/models/{mid}",
        headers=headers,
        json={"capabilities": ["function_calling"]},
    )
    async with AsyncSessionLocal() as db:
        target = await resolve_target(db, mid)
    definitions = [{"type": "function", "function": {"name": "sample"}}]
    assert _supported_tools(target, definitions) == definitions


@pytest.mark.xfail(strict=True, reason="R10: 页面 M tokens 价格按每千 token 计费")
async def test_model_form_million_token_unit_is_not_billed_as_thousand(client):
    user, _, mid, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    await client.put(
        f"/api/v1/models/{mid}",
        headers=headers,
        json={"currency": "M tokens", "input_price": 2},
    )
    async with AsyncSessionLocal() as db:
        target = await resolve_target(db, mid)
    assert calculate_cost(1000, 0, target.input_price, target.output_price) == Decimal(
        "0.002000"
    )


@pytest.mark.xfail(strict=True, reason="R14: USD 与 CNY 费用直接相加并标记 CNY")
async def test_mixed_currencies_are_not_silently_summed_as_cny(client):
    user = await add_user("review-currency", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        for currency, amount in (("USD", "1"), ("CNY", "2")):
            db.add(
                LLMUsageLog(
                    source="model_test",
                    kind="chat",
                    model_name="currency-" + currency,
                    status="success",
                    currency=currency,
                    cost=Decimal(amount),
                )
            )
        await db.commit()
    response = (
        await client.get("/api/v1/analytics/cost?period=today", headers=headers)
    ).json()
    data = response["data"]
    assert not (
        data["currency"] == "CNY"
        and Decimal(data["overview"]["total_cost"]) == Decimal("3")
    ), data["overview"]


@pytest.mark.parametrize(
    "successes,total,expected", [(0, 0, 0), (1, 2, 50), (2, 2, 100)]
)
async def test_tool_rate_database_unit(client, successes, total, expected):
    from src.modules.tool.service import ToolService

    async with AsyncSessionLocal() as db:
        tool = Tool(name="rate-test", type="http_api", status="disabled")
        db.add(tool)
        await db.flush()
        for index in range(total):
            db.add(
                ToolCallLog(
                    tool_id=tool.id,
                    tool_name=tool.name,
                    source="tool_test",
                    arguments={},
                    output="synthetic",
                    success=index < successes,
                    latency_ms=1,
                )
            )
        await db.commit()
        result = await ToolService(db).get_tool(tool.id)
        assert result.success_rate == expected and result.call_count_7d == total


async def test_provider_rotation_and_failed_update_are_atomic(client):
    user, _, _, _, pid = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    base = f"/api/v1/providers/{pid}"
    assert (
        await client.put(base, headers=headers, json={"api_key": "synthetic-one"})
    ).json()["code"] == 200
    bad = (
        await client.put(
            base,
            headers=headers,
            json={
                "name": "must-not-stick",
                "endpoint": "file:///etc/passwd",
                "api_key": "synthetic-two",
            },
        )
    ).json()
    assert bad["code"] != 200
    current = (await client.get(base, headers=headers)).json()["data"]
    assert current["name"] == "review-provider" and current["has_api_key"]
    rotated = (
        await client.put(
            base, headers=headers, json={"endpoint": "http://127.0.0.1:19998/v1"}
        )
    ).json()
    assert rotated["code"] == 200 and not rotated["data"]["has_api_key"]
    await client.put(base, headers=headers, json={"api_key": "synthetic-three"})
    from src.modules.provider.service import ProviderService

    async with AsyncSessionLocal() as db:
        assert await ProviderService(db).get_api_key(pid) == "synthetic-three"


async def test_login_logout_password_change_and_role_revocation_http(client):
    from src.infra.redis_cache import _redis_client
    from test.test_review_a import login

    admin = await add_user("review-auth-admin", superuser=True)
    viewer = await add_user("review-auth-viewer", permissions=["provider:read"])
    first = await login(client, admin.username, "test-password")
    second = await login(client, admin.username, "test-password")
    first_headers = {"Authorization": "Bearer " + first["data"]["access_token"]}
    second_headers = {"Authorization": "Bearer " + second["data"]["access_token"]}
    assert (
        await client.get("/api/v1/users/me", headers=first_headers)
    ).status_code == 200
    assert (await client.post("/api/v1/auth/logout", headers=first_headers)).json()[
        "code"
    ] == 200
    assert (
        await client.get("/api/v1/users/me", headers=first_headers)
    ).status_code == 401
    assert (
        await client.get("/api/v1/users/me", headers=second_headers)
    ).status_code == 200
    viewer_headers = {"Authorization": "Bearer " + token_for(viewer)}
    assert (
        await client.get("/api/v1/providers", headers=viewer_headers)
    ).status_code == 200
    assert await _redis_client.exists(f"perm:user:{viewer.id}")
    assert (
        await client.put(
            f"/api/v1/users/{viewer.id}/roles",
            headers=second_headers,
            json={"role_ids": []},
        )
    ).json()["code"] == 200
    assert (
        await client.get("/api/v1/providers", headers=viewer_headers)
    ).status_code == 403
    changed = await client.put(
        "/api/v1/users/me/password",
        headers=second_headers,
        json={"old_password": "test-password", "new_password": "ReviewNew123"},
    )
    assert changed.json()["code"] == 200
    assert (
        await client.get("/api/v1/users/me", headers=second_headers)
    ).status_code == 401
    assert (await login(client, admin.username, "test-password"))["code"] == 10003
    assert (await login(client, admin.username, "ReviewNew123"))["code"] == 200


async def test_model_disable_and_referenced_model_provider_delete_boundaries(client):
    from src.core.exceptions import BizException

    user, aid, mid, _, pid = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    for path in (f"/api/v1/models/{mid}", f"/api/v1/providers/{pid}"):
        assert (await client.delete(path, headers=headers)).json()["code"] == 409
    assert (
        await client.put(
            f"/api/v1/models/{mid}", headers=headers, json={"status": "unavailable"}
        )
    ).json()["code"] == 200
    with pytest.raises(BizException) as blocked:
        await prepare(aid, user.id)
    assert blocked.value.code == 41004
    await client.put(
        f"/api/v1/models/{mid}", headers=headers, json={"status": "available"}
    )
    assert (await prepare(aid, user.id)).target.model_db_id == mid


async def test_agent_rollback_rejects_deleted_historical_resource(client):
    user, aid, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        tool = Tool(name="historical-tool", type="http_api", status="enabled")
        db.add(tool)
        await db.commit()
        tid = tool.id
    base = f"/api/v1/agents/{aid}"
    await client.put(
        base,
        headers=headers,
        json={
            "config": AgentConfigSchema(tools_enabled=True, tool_ids=[tid]).model_dump()
        },
    )
    await client.post(base + "/publish", headers=headers, json={})
    old = (await client.get(base + "/versions", headers=headers)).json()["data"][0]
    await client.put(
        base, headers=headers, json={"config": AgentConfigSchema().model_dump()}
    )
    await client.post(base + "/publish", headers=headers, json={})
    assert (await client.delete(f"/api/v1/tools/{tid}", headers=headers)).json()[
        "code"
    ] == 200
    before = (await client.get(base, headers=headers)).json()["data"]
    before_versions = (await client.get(base + "/versions", headers=headers)).json()[
        "data"
    ]
    rolled = (
        await client.post(
            base + "/rollback", headers=headers, json={"version_id": old["id"]}
        )
    ).json()
    assert rolled["code"] != 200, rolled["data"]["config"]["tool_ids"]
    after = (await client.get(base, headers=headers)).json()["data"]
    after_versions = (await client.get(base + "/versions", headers=headers)).json()[
        "data"
    ]
    assert (after["config"], after["model_id"], after["version"]) == (
        before["config"],
        before["model_id"],
        before["version"],
    )
    assert [(item["id"], item["is_current"]) for item in after_versions] == [
        (item["id"], item["is_current"]) for item in before_versions
    ]


async def test_stream_generator_close_persists_cancelled_partial_reply(monkeypatch):
    from src.infra.chat_limits import ChatLease

    user, aid, *_ = await resources()
    context = await prepare(aid, user.id)

    async def model(*args, **kwargs):
        yield ChatChunk(content="partial-review-answer")
        await asyncio.Event().wait()

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    lease = ChatLease(
        SimpleNamespace(zrem=AsyncMock()), "synthetic-slot", "synthetic-token"
    )
    stream = lease.wrap(stream_agent_chat(context, "next"))
    for _ in range(4):
        if (await anext(stream)).startswith("event: token"):
            break
    await stream.aclose()
    async with AsyncSessionLocal() as db:
        assistant = await db.scalar(
            select(Message).where(
                Message.conversation_id == context.conversation_id,
                Message.role == "assistant",
            )
        )
        assert (
            assistant is not None
            and assistant.status == "cancelled"
            and assistant.content == "partial-review-answer"
        )


def install_stream_mock(monkeypatch, function_name=None):
    """仅替换 SDK 网络传输，保留真实客户端解析及用量记录。"""
    import httpx2

    from src.infra import llm_client
    from test.test_llm_clients import install_openai_mock

    requests = []

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        delta = {"content": "合成答案 [1]"}
        finish = "stop"
        if function_name and len(requests) == 1:
            assert payload["tools"][0]["function"]["name"] == function_name
            delta = {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "review-call",
                        "type": "function",
                        "function": {"name": function_name, "arguments": "{}"},
                    }
                ]
            }
            finish = "tool_calls"
        frame = {
            "id": "review-completion",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": payload["model"],
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        }
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="data: " + json.dumps(frame) + "\n\ndata: [DONE]\n\n",
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    return requests


async def test_runtime_repeated_tool_calls_stop_within_six_model_rounds(monkeypatch):
    from src.modules.tool.executor import ToolExecutionResult

    user, aid, *_ = await resources()
    async with AsyncSessionLocal() as db:
        tool = Tool(
            name="repeat_tool",
            type="http_api",
            status="enabled",
            config={},
            function_definition={
                "name": "repeat_tool",
                "description": "合成重复调用",
                "parameters": {"type": "object"},
            },
        )
        db.add(tool)
        await db.flush()
        agent = await db.get(Agent, aid)
        agent.config = AgentConfigSchema(
            tools_enabled=True, tool_ids=[tool.id]
        ).model_dump()
        await db.commit()
    context = await prepare(aid, user.id)
    count = 0

    async def model(*args, **kwargs):
        nonlocal count
        count += 1
        if kwargs["tools"]:
            yield ChatChunk(
                tool_calls=[
                    {
                        "id": f"repeat-{count}",
                        "type": "function",
                        "function": {"name": "repeat_tool", "arguments": "{}"},
                    }
                ],
                done=True,
            )
        else:
            yield ChatChunk(content="stopped", done=True)

    executor = AsyncMock(return_value=ToolExecutionResult(True, output="synthetic"))
    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    monkeypatch.setattr("src.modules.agent.runtime.execute_tool", executor)

    async def consume():
        return [event async for event in stream_agent_chat(context, "next")]

    events = await asyncio.wait_for(consume(), 10)
    assert count == 6 and executor.await_count == 2
    assert any('"success": false' in event and "重复调用" in event for event in events)
    assert events[-1].startswith("event: done")


async def test_http_tool_timeout_is_a_failed_result_with_bounded_request(monkeypatch):
    import httpx

    from src.modules.tool import executor

    captured = []
    original_client = httpx.AsyncClient

    def handler(request):
        captured.append(request.extensions["timeout"])
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    class TimeoutClient(original_client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(executor.httpx, "AsyncClient", TimeoutClient)
    monkeypatch.setattr(executor, "_validate_url", AsyncMock())
    result = await executor.execute_http_tool(
        {"url": "https://synthetic.example.test/path", "timeout": 1000},
        {"parameters": {"type": "object"}},
        {},
    )
    assert not result.success and "synthetic timeout" in result.error
    assert captured[0]["read"] == 1


async def test_tool_configuration_agent_execution_and_usage_chain(client, monkeypatch):
    import httpx

    from src.modules.conversation.model import Conversation
    from src.modules.tool import executor

    user, aid, *_ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    created = (
        await client.post(
            "/api/v1/tools",
            headers=headers,
            json={
                "name": "review_tool",
                "type": "http_api",
                "function_definition": {
                    "name": "review_tool",
                    "description": "合成工具",
                    "parameters": {"type": "object", "additionalProperties": False},
                },
                "config": {
                    "url": "https://synthetic.example.test/path",
                    "headers": {"Authorization": "synthetic-key"},
                },
            },
        )
    ).json()["data"]
    tid = created["id"]
    assert (
        await client.put(
            f"/api/v1/tools/{tid}", headers=headers, json={"description": "已编辑"}
        )
    ).json()["code"] == 200
    await client.post(f"/api/v1/tools/{tid}/enable", headers=headers)
    await client.put(
        f"/api/v1/agents/{aid}",
        headers=headers,
        json={
            "config": AgentConfigSchema(tools_enabled=True, tool_ids=[tid]).model_dump()
        },
    )
    requests = install_stream_mock(monkeypatch, "review_tool")
    original_client = httpx.AsyncClient
    monkeypatch.setattr(executor, "_validate_url", AsyncMock())

    class MockToolClient(original_client):
        def __init__(self, **kwargs):
            kwargs.setdefault(
                "transport",
                httpx.MockTransport(
                    lambda request: httpx.Response(200, json={"answer": "synthetic"})
                ),
            )
            super().__init__(**kwargs)

    monkeypatch.setattr(executor.httpx, "AsyncClient", MockToolClient)
    context = await prepare(aid, user.id)
    events = [event async for event in stream_agent_chat(context, "next")]
    assert any(
        event.startswith("event: done") and '"status": "success"' in event
        for event in events
    )
    assert len(requests) == 2
    async with AsyncSessionLocal() as db:
        logs = (await db.scalars(select(ToolCallLog))).all()
        messages = (
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == context.conversation_id)
                .order_by(Message.id)
            )
        ).all()
        usage = (
            await db.scalars(
                select(LLMUsageLog).where(
                    LLMUsageLog.conversation_id == context.conversation_id
                )
            )
        ).all()
        conv = await db.get(Conversation, context.conversation_id)
        assert len(logs) == 1 and logs[0].success and logs[0].tool_id == tid
        assert [item.role for item in messages] == [
            "user",
            "assistant",
            "tool",
            "assistant",
        ]
        assert len(usage) == 2 and sum(item.total_tokens for item in usage) == 14
        assert conv.total_tokens == 14 and all(
            item.message_id in {m.id for m in messages if m.role == "assistant"}
            for item in usage
        )


@pytest.mark.skipif(
    os.environ.get("CG_REVIEW_STORAGE") != "1",
    reason="仅显式启用真实 cg 存储验收；模型仍全部 mock",
)
async def test_real_storage_upload_retrieval_agent_answer_and_delete_chain(
    client, monkeypatch
):
    from fastapi import BackgroundTasks

    from src.core.config import get_settings
    from src.infra import milvus_client, minio_client
    from src.modules.knowledge.processing import pipeline
    from src.modules.knowledge.retrieval import retrieve
    from src.modules.knowledge.schema import KnowledgeBaseCreate
    from src.modules.knowledge.service import KnowledgeService
    from src.modules.usage.service import record_usage

    settings = get_settings()
    assert settings.DB_NAME == "chenguang_test" and settings.REDIS_DB == 15
    # 只使用已核对的 cg 端口、独立集合前缀及本用例上传的对象，不动开发数据。
    monkeypatch.setattr(settings, "MILVUS_URI", "http://127.0.0.1:19531")
    monkeypatch.setattr(
        settings,
        "MILVUS_COLLECTION_PREFIX",
        "cg_review_20261130_" + uuid.uuid4().hex[:8] + "_",
    )
    monkeypatch.setattr(milvus_client, "_client", None)
    user, aid, *_ = await resources()

    async def embed(texts, *, source, usage_context, dimensions, **kwargs):
        await record_usage(
            usage_context,
            kind="embedding",
            prompt_tokens=len(texts),
            usage_estimated=True,
        )
        return SimpleNamespace(
            vectors=[[1.0] + [0.0] * (dimensions - 1) for _ in texts]
        )

    monkeypatch.setattr(pipeline, "embed_texts", embed)
    monkeypatch.setattr("src.modules.knowledge.retrieval.embed_texts", embed)
    requests = install_stream_mock(monkeypatch)
    kid = None
    path = None
    try:
        async with AsyncSessionLocal() as db:
            svc = KnowledgeService(db)
            kb = await svc.create_kb(
                KnowledgeBaseCreate(
                    name="review-storage", embedding_model=settings.EMBEDDING_MODEL
                )
            )
            await db.commit()
            kid = kb.id
            tasks = BackgroundTasks()
            doc = await svc.upload_document(
                kb_id=kid,
                file_name="review.txt",
                content_type="text/plain",
                file_bytes="辰光合成验收：退款期限七天。".encode(),
                current_user=user.username,
                background_tasks=tasks,
            )
            path = doc.minio_path
            did = doc.id
            await tasks()
        async with AsyncSessionLocal() as db:
            assert (await db.get(Document, did)).status == "completed"
            # Milvus 默认有界一致性可能暂时不可见；记录实际轮询次数，不把最终一致性当作立即成功。
            for attempt in range(30):
                chunks = await retrieve(
                    db,
                    [kid],
                    "退款期限",
                    strategy="hybrid",
                    top_k=5,
                    similarity_threshold=0,
                    usage_ctx=None,
                )
                if chunks:
                    break
                await asyncio.sleep(0.3)
            print(f"storage_visibility_attempts={attempt + 1}")
            assert chunks and "七天" in chunks[0].content
            await db.commit()
            agent = await db.get(Agent, aid)
            agent.config = AgentConfigSchema(
                rag_enabled=True, knowledge_base_ids=[kid], similarity_threshold=0
            ).model_dump()
            await db.commit()
        context = await prepare(aid, user.id)
        events = [event async for event in stream_agent_chat(context, "退款期限")]
        assert any(event.startswith("event: token") for event in events)
        assert "七天" in requests[0]["messages"][0]["content"]
        async with AsyncSessionLocal() as db:
            logs = (await db.scalars(select(LLMUsageLog))).all()
            assert any(item.kind == "embedding" for item in logs) and any(
                item.kind == "chat" for item in logs
            )
            agent = await db.get(Agent, aid)
            agent.config = AgentConfigSchema().model_dump()
            await db.commit()
            tasks = BackgroundTasks()
            await KnowledgeService(db).delete_kb(kid, tasks)
            await tasks()
            assert await db.get(KnowledgeBase, kid) is None
        assert not await asyncio.to_thread(
            milvus_client._get_client().has_collection,
            milvus_client._collection_name(kid),
        )
        import minio.error

        with pytest.raises(minio.error.S3Error) as error:
            await asyncio.to_thread(minio_client.download_file, path)
        assert error.value.code == "NoSuchKey"
    finally:
        if kid is not None:
            await milvus_client.drop_collection(kid)
        if path:
            await asyncio.to_thread(minio_client.delete_object, path)
        client_instance = milvus_client._client
        if client_instance is not None:
            await asyncio.to_thread(client_instance.close)
