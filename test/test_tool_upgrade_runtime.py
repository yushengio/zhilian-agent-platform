"""真实 SDK 解析 + 测试库查询 + 新内置工具的 Agent 闭环。"""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal, engine
from src.modules.agent.model import Agent
from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
from src.modules.agent.schema import AgentConfigSchema
from src.modules.conversation.model import Conversation, Message
from src.modules.tool.builtins.registry import sync_builtins
from src.modules.tool.datasources.model import ToolDatasource
from src.modules.tool.model import Tool, ToolCallLog
from src.modules.usage.model import LLMUsageLog
from src.utils.crypto_utils import encrypt
from test.test_llm_clients import install_openai_mock
from test.test_review_20261130 import resources


@pytest.mark.asyncio(loop_scope="session")
async def test_sdk_db_query_and_new_builtin_persist_messages_logs_and_usage(
    monkeypatch,
):
    import httpx2

    from src.infra import llm_client

    user, aid, *_ = await resources()
    settings = get_settings()
    platform = SimpleNamespace(
        DB_HOST=settings.DB_HOST,
        DB_PORT=settings.DB_PORT,
        DB_NAME="chenguang",
        TOOL_DB_ALLOW_PRIVATE=True,
    )
    monkeypatch.setattr(
        "src.modules.tool.datasources.security.get_settings", lambda: platform
    )
    async with engine.begin() as db:
        await db.execute(
            text(
                "CREATE TABLE IF NOT EXISTS cg_tool_runtime_example (id INT PRIMARY KEY, name VARCHAR(40))"
            )
        )
        await db.execute(text("DELETE FROM cg_tool_runtime_example"))
        await db.execute(text("INSERT INTO cg_tool_runtime_example VALUES(1,'demo')"))
    try:
        async with AsyncSessionLocal() as db:
            await sync_builtins(db)
            source = ToolDatasource(
                name="runtime",
                host=settings.DB_HOST,
                port=settings.DB_PORT,
                database="chenguang_test",
                username=settings.DB_USER,
                password=encrypt(settings.DB_PASSWORD),
            )
            db.add(source)
            await db.flush()
            query = Tool(
                name="runtime_query",
                type="db_query",
                status="enabled",
                config={
                    "datasource_id": source.id,
                    "sql": "SELECT id FROM cg_tool_runtime_example WHERE name=:name",
                },
                function_definition={
                    "name": "runtime_query",
                    "description": "示例查询",
                    "parameters": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}},
                        "required": ["name"],
                        "additionalProperties": False,
                    },
                },
            )
            db.add(query)
            await db.flush()
            builtin = await db.scalar(select(Tool).where(Tool.name == "text_stats"))
            agent = await db.get(Agent, aid)
            agent.config = AgentConfigSchema(
                tools_enabled=True, tool_ids=[query.id, builtin.id]
            ).model_dump()
            await db.commit()
            context = await prepare_agent_chat(
                db, aid, user.id, message="query", conversation_id=None, use_draft=True
            )
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            delta = {"content": "已查询"}
            finish = "stop"
            if len(requests) == 1:
                delta = {
                    "tool_calls": [
                        {
                            "index": i,
                            "id": f"upgrade-{i}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                        for i, (name, args) in enumerate(
                            [
                                ("runtime_query", {"name": "demo"}),
                                ("text_stats", {"text": "你好 abc"}),
                            ]
                        )
                    ]
                }
                finish = "tool_calls"
            frame = {
                "id": "upgrade",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": body["model"],
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 2,
                    "total_tokens": 7,
                },
            }
            return httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text="data: " + json.dumps(frame) + "\n\ndata: [DONE]\n\n",
            )

        install_openai_mock(monkeypatch, llm_client, handler)
        events = [event async for event in stream_agent_chat(context, "query")]
        assert events[-1].startswith("event: done") and len(requests) == 2
        async with AsyncSessionLocal() as db:
            logs = list(
                (
                    await db.scalars(
                        select(ToolCallLog).where(
                            ToolCallLog.conversation_id == context.conversation_id
                        )
                    )
                ).all()
            )
            assert len(logs) == 2 and all(log.success for log in logs)
            assert json.loads(
                next(log.output for log in logs if log.tool_name == "runtime_query")
            )["rows"] == [{"id": 1}]
            messages = list(
                (
                    await db.scalars(
                        select(Message)
                        .where(Message.conversation_id == context.conversation_id)
                        .order_by(Message.id)
                    )
                ).all()
            )
            assert [m.role for m in messages] == [
                "user",
                "assistant",
                "tool",
                "tool",
                "assistant",
            ]
            bills = list(
                (
                    await db.scalars(
                        select(LLMUsageLog).where(
                            LLMUsageLog.conversation_id == context.conversation_id
                        )
                    )
                ).all()
            )
            assert len(bills) == 2 and sum(b.total_tokens for b in bills) == 14
            assert (
                await db.get(Conversation, context.conversation_id)
            ).total_tokens == 14
            assert all(
                b.message_id in [m.id for m in messages if m.role == "assistant"]
                for b in bills
            )
    finally:
        async with engine.begin() as db:
            await db.execute(text("DROP TABLE cg_tool_runtime_example"))
