"""运行时工具授权、消息配对和关闭时用量的回归。"""

import json
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import ChatChunk
from src.modules.agent.model import Agent
from src.modules.agent.runtime import _trim_history, stream_agent_chat
from src.modules.agent.schema import AgentConfigSchema
from src.modules.conversation.model import Message
from src.modules.tool.model import Tool
from src.modules.usage.model import LLMUsageLog
from test.test_review_20261130 import install_stream_mock, prepare, resources

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize("state", ["unbound", "disabled", "tools_off", "disabled_rag"])
async def test_model_cannot_invoke_undeclared_builtin(monkeypatch, state):
    user, aid, *_ = await resources()
    async with AsyncSessionLocal() as db:
        tool = Tool(
            name="knowledge_search" if state == "disabled_rag" else "calculator",
            type="builtin",
            status="disabled" if state in {"disabled", "disabled_rag"} else "enabled",
            function_definition={
                "name": "calculator",
                "description": "计算",
                "parameters": {"type": "object"},
            },
        )
        db.add(tool)
        await db.flush()
        agent = await db.get(Agent, aid)
        agent.config = AgentConfigSchema(
            tools_enabled=state != "tools_off",
            tool_ids=[] if state in {"unbound", "disabled_rag"} else [tool.id],
            rag_enabled=state == "disabled_rag",
            knowledge_base_ids=[999] if state == "disabled_rag" else [],
        ).model_dump()
        await db.commit()
    context = await prepare(aid, user.id)
    count = 0

    async def model(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 1:
            yield ChatChunk(
                tool_calls=[
                    {
                        "id": "forged-call",
                        "type": "function",
                        "function": {
                            "name": "knowledge_search"
                            if state == "disabled_rag"
                            else "calculator",
                            "arguments": json.dumps(
                                {"query": "synthetic"}
                                if state == "disabled_rag"
                                else {"expression": "1+1"}
                            ),
                        },
                    }
                ],
                done=True,
            )
        else:
            yield ChatChunk(content="denied", done=True)

    builtin = AsyncMock(return_value="must not execute")
    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", model)
    monkeypatch.setattr(
        "src.modules.agent.runtime.retrieve", AsyncMock(return_value=[])
    )
    monkeypatch.setattr("src.modules.tool.builtins.registry.run_builtin", builtin)
    events = [event async for event in stream_agent_chat(context, "next")]
    builtin.assert_not_called()
    assert any('"success": false' in event for event in events)


async def test_real_database_history_keeps_tool_call_pairs():
    user, aid, *_ = await resources()
    first = await prepare(aid, user.id)
    call = {
        "id": "paired-call",
        "type": "function",
        "function": {"name": "calculator", "arguments": "{}"},
    }
    async with AsyncSessionLocal() as db:
        for role, values in [
            ("assistant", {"content": "", "tool_calls": [call]}),
            ("tool", {"content": "2", "tool_call_id": "paired-call"}),
            ("assistant", {"content": "answer"}),
        ]:
            db.add(
                Message(
                    conversation_id=first.conversation_id,
                    role=role,
                    status="success",
                    **values,
                )
            )
            await db.flush()
        await db.commit()
    context = await prepare(aid, user.id, first.conversation_id)
    trimmed = _trim_history(
        context.history,
        20,
        128000,
        {"role": "system", "content": "s"},
        {"role": "user", "content": "next"},
    )
    assert [item["role"] for item in trimmed] == [
        "user",
        "assistant",
        "tool",
        "assistant",
    ]
    assert trimmed[1]["tool_calls"][0]["id"] == trimmed[2]["tool_call_id"]


async def test_aclose_closes_sdk_stream_and_links_cancelled_usage(monkeypatch):
    user, aid, *_ = await resources()
    install_stream_mock(monkeypatch)
    context = await prepare(aid, user.id)
    stream = stream_agent_chat(context, "next")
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
        usage = (
            await db.scalars(
                select(LLMUsageLog).where(
                    LLMUsageLog.conversation_id == context.conversation_id
                )
            )
        ).all()
        assert assistant is not None and assistant.status == "cancelled"
        assert (
            len(usage) == 1
            and usage[0].status == "cancelled"
            and usage[0].message_id == assistant.id
        )
        assert (
            assistant.prompt_tokens + assistant.completion_tokens
            == usage[0].total_tokens
        )


async def test_close_after_done_preserves_successful_reply(monkeypatch):
    user, aid, *_ = await resources()
    install_stream_mock(monkeypatch)
    context = await prepare(aid, user.id)
    stream = stream_agent_chat(context, "next")
    async for event in stream:
        if event.startswith("event: done"):
            break
    await stream.aclose()
    async with AsyncSessionLocal() as db:
        assistant = await db.scalar(
            select(Message).where(
                Message.conversation_id == context.conversation_id,
                Message.role == "assistant",
            )
        )
        assert assistant.status == "success"
