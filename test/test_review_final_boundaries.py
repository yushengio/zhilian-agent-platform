"""最终独立复核发现的域名、回滚快照及断开工具历史边界。"""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from src.core.exceptions import BizException
from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import ChatChunk
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.runtime import stream_agent_chat
from src.modules.agent.schema import AgentConfigSchema, RollbackRequest
from src.modules.agent.service import AgentService
from src.modules.agent.version_snapshot import snapshot_config
from src.modules.conversation.model import Conversation, Message
from src.modules.tool.model import Tool
from src.modules.tool.service import ToolService
from test.test_review_20261130 import prepare, resources

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_close_between_multiple_tool_events_cancels_already_started_task(
    monkeypatch,
):
    user, aid, tid, _ = await _archived_tool()
    async with AsyncSessionLocal() as db:
        agent = await db.get(Agent, aid)
        agent.config = AgentConfigSchema(
            tools_enabled=True, tool_ids=[tid]
        ).model_dump()
        await db.commit()
    context = await prepare(aid, user.id)
    entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def tool(*args):
        entered.set()
        try:
            await release.wait()
        finally:
            finished.set()

    async def model(*args, **kwargs):
        yield ChatChunk(
            tool_calls=[
                {
                    "id": key,
                    "type": "function",
                    "function": {"name": "archived", "arguments": "{}"},
                }
                for key in ("first", "second")
            ],
            done=True,
        )

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    monkeypatch.setattr("src.modules.agent.runtime._run_runtime_tool", tool)
    stream = stream_agent_chat(context, "first")
    try:
        count = 0
        for _ in range(10):
            if (await anext(stream)).startswith("event: tool_call"):
                count += 1
                if count == 2:
                    break
        await asyncio.wait_for(entered.wait(), 1)
        await stream.aclose()
        assert finished.is_set(), "关闭流后不应遗留后台工具任务"
    finally:
        release.set()
        await stream.aclose()
        await asyncio.wait_for(finished.wait(), 1)


async def test_header_origin_uses_actual_http_client_idna_semantics():
    assert (
        httpx.URL("https://faß.example").raw_host
        != httpx.URL("https://fass.example").raw_host
    )
    previous = {
        "url": "https://faß.example/old",
        "headers": {"Authorization": "synthetic-encrypted"},
    }
    changed = ToolService._encrypt_headers(
        {"url": "https://fass.example/new", "headers": {"Authorization": "******"}},
        previous,
    )
    assert changed["headers"] == {}
    same = ToolService._encrypt_headers(
        {
            "url": "https://xn--fa-hia.example/new",
            "headers": {"Authorization": "******"},
        },
        previous,
    )
    assert same["headers"] == previous["headers"]


async def test_new_tool_placeholder_without_prior_secret_returns_business_validation_error(
    client,
):
    from src.modules.tool.model import Tool
    from test.test_review_20261130 import resources
    from test.test_security import token_for

    user, *_ = await resources()
    response = await client.post(
        "/api/v1/tools",
        headers={"Authorization": "Bearer " + token_for(user)},
        json={
            "name": "placeholder-without-secret",
            "type": "http_api",
            "function_definition": {
                "name": "placeholder_without_secret",
                "description": "拒绝无来源的密钥占位符",
                "parameters": {"type": "object"},
            },
            "config": {
                "url": "https://example.test/api",
                "headers": {"Authorization": "******"},
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 44006
    assert "占位符" in body["message"]
    async with AsyncSessionLocal() as db:
        assert await db.scalar(
            select(Tool.id).where(Tool.name == "placeholder-without-secret")
        ) is None


async def _archived_tool():
    user, aid, ma, *_ = await resources()
    async with AsyncSessionLocal() as db:
        tool = Tool(
            name="archived",
            type="http_api",
            status="enabled",
            function_definition={"name": "archived", "parameters": {"type": "object"}},
        )
        db.add(tool)
        await db.flush()
        version = AgentVersion(
            agent_id=aid,
            version="v0.2",
            config=snapshot_config(
                AgentConfigSchema(tool_ids=[tool.id]).model_dump(), ma
            ),
            is_current=False,
        )
        db.add(version)
        await db.commit()
        return user, aid, tool.id, version.id


async def test_rollback_checks_deleted_reference_against_current_fact_not_old_rr_view():
    _, aid, tid, vid = await _archived_tool()
    async with AsyncSessionLocal() as reader:
        assert await reader.scalar(select(Tool.id).where(Tool.id == tid)) == tid
        async with AsyncSessionLocal() as writer:
            await ToolService(writer).delete_tool(tid)
            await writer.commit()
        with pytest.raises(BizException) as error:
            await AgentService(reader).rollback(aid, RollbackRequest(version_id=vid))
        assert error.value.code == 45005
        await reader.rollback()
    async with AsyncSessionLocal() as db:
        assert not (await db.get(Agent, aid)).config.get("tool_ids")
        assert not (await db.get(AgentVersion, vid)).is_current


async def test_delete_rechecks_reference_created_after_its_rr_snapshot():
    _, aid, tid, vid = await _archived_tool()
    async with AsyncSessionLocal() as deleting:
        await deleting.scalar(select(Agent.config).where(Agent.id == aid))
        async with AsyncSessionLocal() as restoring:
            await AgentService(restoring).rollback(aid, RollbackRequest(version_id=vid))
            await restoring.commit()
        with pytest.raises(BizException) as error:
            await ToolService(deleting).delete_tool(tid)
        assert error.value.code == 409


async def test_resource_delete_waits_for_restore_then_checks_new_current_reference():
    _, aid, tid, vid = await _archived_tool()

    async def delete():
        async with AsyncSessionLocal() as db:
            try:
                await ToolService(db).delete_tool(tid)
                await db.commit()
            except BizException as error:
                assert error.code == 409
                return "rejected"
            return "deleted"

    async with AsyncSessionLocal() as restoring:
        await AgentService(restoring).rollback(aid, RollbackRequest(version_id=vid))
        deletion = asyncio.create_task(delete())
        try:
            await asyncio.wait({deletion}, timeout=0.1)
            assert not deletion.done()
            await restoring.commit()
            assert await asyncio.wait_for(deletion, 5) == "rejected"
        finally:
            if not deletion.done():
                deletion.cancel()
            await asyncio.gather(deletion, return_exceptions=True)


async def test_close_on_tool_declaration_does_not_replay_unpaired_tool_calls(
    monkeypatch,
):
    user, aid, tid, _ = await _archived_tool()
    async with AsyncSessionLocal() as db:
        agent = await db.get(Agent, aid)
        agent.config = AgentConfigSchema(
            tools_enabled=True, tool_ids=[tid]
        ).model_dump()
        await db.commit()
    context = await prepare(aid, user.id)

    async def model(*args, **kwargs):
        yield ChatChunk(
            content="partial explanation",
            tool_calls=[
                {
                    "id": "unfinished",
                    "type": "function",
                    "function": {"name": "archived", "arguments": "{}"},
                }
            ],
            done=True,
        )

    execute = AsyncMock()
    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    monkeypatch.setattr("src.modules.agent.runtime._run_runtime_tool", execute)
    stream = stream_agent_chat(context, "first")
    for _ in range(8):
        if (await anext(stream)).startswith("event: tool_call"):
            break
    else:
        pytest.fail("没有工具调用事件")
    await stream.aclose()
    execute.assert_not_awaited()

    async with AsyncSessionLocal() as db:
        cancelled = await db.scalar(
            select(Message).where(
                Message.conversation_id == context.conversation_id,
                Message.role == "assistant",
            )
        )
        assert (
            cancelled.status == "cancelled"
            and cancelled.content == "partial explanation"
        )
    next_context = await prepare(aid, user.id, conversation_id=context.conversation_id)
    seen = []

    async def next_model(_target, messages, **kwargs):
        seen.extend(messages)
        yield ChatChunk(content="next answer", done=True)

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", next_model)
    _ = [event async for event in stream_agent_chat(next_context, "second")]
    declared = {
        call["id"] for message in seen for call in message.get("tool_calls", [])
    }
    results = {message["tool_call_id"] for message in seen if message["role"] == "tool"}
    assert declared == results, json.dumps(seen, ensure_ascii=False)
    execute.assert_not_awaited()


async def test_close_after_first_conversation_frame_finishes_without_calling_model(
    monkeypatch,
):
    user, aid, *_ = await resources()
    context = await prepare(aid, user.id)
    model = AsyncMock()
    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    stream = stream_agent_chat(context, "first")
    assert (await anext(stream)).startswith("event: conversation")
    await stream.aclose()
    model.assert_not_called()
    async with AsyncSessionLocal() as db:
        assert (
            await db.get(Conversation, context.conversation_id)
        ).status == "completed"
        cancelled = list(
            (
                await db.scalars(
                    select(Message).where(
                        Message.conversation_id == context.conversation_id,
                        Message.status == "cancelled",
                    )
                )
            ).all()
        )
        assert len(cancelled) == 1


async def test_partial_tool_group_history_is_paired_without_reexecuting_missing_tool(
    monkeypatch,
):
    user, aid, *_ = await resources()
    context = await prepare(aid, user.id)
    async with AsyncSessionLocal() as db:
        db.add(
            Message(
                conversation_id=context.conversation_id,
                role="assistant",
                content="partial",
                status="cancelled",
                tool_calls=[
                    {
                        "id": key,
                        "type": "function",
                        "function": {"name": "example", "arguments": "{}"},
                    }
                    for key in ("done", "missing")
                ],
            )
        )
        db.add(
            Message(
                conversation_id=context.conversation_id,
                role="tool",
                content="saved-result",
                tool_call_id="done",
                status="success",
            )
        )
        await db.commit()
    next_context = await prepare(aid, user.id, conversation_id=context.conversation_id)
    seen = []

    async def next_model(_target, messages, **kwargs):
        seen.extend(messages)
        yield ChatChunk(content="next", done=True)

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", next_model)
    execute = AsyncMock()
    monkeypatch.setattr("src.modules.agent.runtime._run_runtime_tool", execute)
    _ = [event async for event in stream_agent_chat(next_context, "next")]
    declared = {
        call["id"] for message in seen for call in message.get("tool_calls", [])
    }
    results = {message["tool_call_id"] for message in seen if message["role"] == "tool"}
    assert declared == results
    assert any(m["content"] == "saved-result" for m in seen)
    execute.assert_not_awaited()
