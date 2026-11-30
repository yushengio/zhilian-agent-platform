import asyncio

import pytest
from sqlalchemy import select


def test_history_trim_preserves_tool_call_groups():
    from src.modules.agent.runtime import _trim_history

    history = [
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call"}]},
        {"role": "tool", "tool_call_id": "call", "content": "result"},
        {"role": "assistant", "content": "answer"},
        {"role": "user", "content": "latest"},
        {"role": "assistant", "content": "latest answer"},
    ]
    trimmed = _trim_history(
        history,
        2,
        10000,
        {"role": "system", "content": "system"},
        {"role": "user", "content": "now"},
    )
    assert trimmed == history
    smaller = _trim_history(
        history,
        1,
        10000,
        {"role": "system", "content": "system"},
        {"role": "user", "content": "now"},
    )
    assert smaller == history[4:]


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_runtime_persists_streamed_answer_and_named_events(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import ChatChunk, LLMTarget
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import RuntimeContext, stream_agent_chat
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.conversation.model import Conversation, Message
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="runtime-test-user",
            email="runtime-test@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="runtime-test-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        conversation = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            source="debug",
            title="hello",
            status="active",
            tags=[],
        )
        db.add(conversation)
        await db.flush()
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content="hello",
            status="success",
        )
        db.add(user_message)
        await db.flush()
        context = RuntimeContext(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            config=AgentConfigSchema(),
            target=LLMTarget(
                provider_id=1,
                provider_type="test",
                base_url="https://mock.example",
                api_key="x",
                model_db_id=1,
                model_name="mock",
                input_price=0,
                output_price=0,
                currency="CNY",
                capabilities=[],
                context_length=10000,
            ),
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            history=[],
            tools=[],
        )
        await db.commit()

    async def fake_chat_stream(*_args, **_kwargs):
        yield ChatChunk(content="hello ")
        yield ChatChunk(content="world")
        yield ChatChunk(
            usage={"prompt_tokens": 5, "completion_tokens": 2},
            latency_ms=9,
            first_token_ms=3,
            done=True,
        )

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", fake_chat_stream)
    events = [event async for event in stream_agent_chat(context, "hello")]
    assert any(event.startswith("event: token") for event in events)
    assert any(event.startswith("event: done") for event in events)
    async with AsyncSessionLocal() as db:
        messages = list(
            (
                await db.scalars(
                    select(Message)
                    .where(Message.conversation_id == context.conversation_id)
                    .order_by(Message.id)
                )
            ).all()
        )
        assert [item.role for item in messages] == ["user", "assistant"]
        assert messages[-1].content == "hello world"
        assert messages[-1].trace


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_runtime_persists_error_assistant_when_model_fails(monkeypatch):
    from src.core.exceptions import BizException
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import LLMTarget
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import RuntimeContext, stream_agent_chat
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.conversation.model import Conversation, Message
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="runtime-error-user",
            email="runtime-error@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="runtime-error-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        conversation = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            source="debug",
            title="fail",
            status="active",
            tags=[],
        )
        db.add(conversation)
        await db.flush()
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content="fail",
            status="success",
        )
        db.add(user_message)
        await db.flush()
        context = RuntimeContext(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            config=AgentConfigSchema(),
            target=LLMTarget(
                provider_id=1,
                provider_type="test",
                base_url="https://mock",
                api_key="x",
                model_db_id=1,
                model_name="mock",
                input_price=0,
                output_price=0,
                currency="CNY",
                capabilities=[],
            ),
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            history=[],
            tools=[],
        )
        conversation_id = conversation.id
        await db.commit()

    async def failing_stream(*_args, **_kwargs):
        raise BizException(code=502, message="model failed")
        yield

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", failing_stream)
    events = [event async for event in stream_agent_chat(context, "fail")]
    assert any(event.startswith("event: error") for event in events)
    async with AsyncSessionLocal() as db:
        assistant = await db.scalar(
            select(Message).where(
                Message.conversation_id == conversation_id, Message.role == "assistant"
            )
        )
        assert (
            assistant is not None
            and assistant.status == "error"
            and assistant.error_message == "model failed"
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_runtime_saves_partial_answer_as_cancelled(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import ChatChunk, LLMTarget
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import RuntimeContext, stream_agent_chat
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.conversation.model import Conversation, Message
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="runtime-cancel-user",
            email="runtime-cancel@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="runtime-cancel-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        conversation = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            source="debug",
            title="partial",
            status="active",
            tags=[],
        )
        db.add(conversation)
        await db.flush()
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content="partial",
            status="success",
        )
        db.add(user_message)
        await db.flush()
        context = RuntimeContext(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            config=AgentConfigSchema(),
            target=LLMTarget(
                provider_id=1,
                provider_type="test",
                base_url="https://mock",
                api_key="x",
                model_db_id=1,
                model_name="mock",
                input_price=0,
                output_price=0,
                currency="CNY",
                capabilities=[],
            ),
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            history=[],
            tools=[],
        )
        conversation_id = conversation.id
        await db.commit()

    async def cancelled_stream(*_args, **_kwargs):
        yield ChatChunk(content="partial answer")
        raise asyncio.CancelledError()

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", cancelled_stream)
    with pytest.raises(asyncio.CancelledError):
        _ = [event async for event in stream_agent_chat(context, "partial")]
    async with AsyncSessionLocal() as db:
        assistant = await db.scalar(
            select(Message).where(
                Message.conversation_id == conversation_id, Message.role == "assistant"
            )
        )
        assert (
            assistant is not None
            and assistant.status == "cancelled"
            and assistant.content == "partial answer"
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_runtime_executes_tool_then_persists_result_and_final_answer(
    monkeypatch,
):
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import ChatChunk, LLMTarget
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import RuntimeContext, stream_agent_chat
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.conversation.model import Conversation, Message
    from src.modules.tool.builtins.registry import BUILTINS
    from src.modules.tool.model import Tool, ToolCallLog
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="runtime-tool-user",
            email="runtime-tool@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="runtime-tool-agent", type="conversation", config={})
        db.add_all([user, agent])
        tool = Tool(
            name="calculator",
            description=BUILTINS["calculator"]["description"],
            type="builtin",
            status="enabled",
            function_definition={"name": "calculator", **BUILTINS["calculator"]},
        )
        db.add(tool)
        await db.flush()
        conversation = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            source="debug",
            title="calc",
            status="active",
            tags=[],
        )
        db.add(conversation)
        await db.flush()
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content="1+2",
            status="success",
        )
        db.add(user_message)
        await db.flush()
        context = RuntimeContext(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=user.id,
            config=AgentConfigSchema(tools_enabled=True, tool_ids=[tool.id]),
            target=LLMTarget(
                provider_id=1,
                provider_type="test",
                base_url="https://mock.example",
                api_key="x",
                model_db_id=1,
                model_name="mock",
                input_price=0,
                output_price=0,
                currency="CNY",
                capabilities=["function_call"],
                context_length=10000,
            ),
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            history=[],
            tools=[tool],
        )
        conversation_id = conversation.id
        await db.commit()

    rounds = 0

    async def fake_chat_stream(*_args, **_kwargs):
        nonlocal rounds
        rounds += 1
        if rounds == 1:
            yield ChatChunk(
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "calculator",
                            "arguments": '{"expression":"(1+2)*3"}',
                        },
                    }
                ],
                usage={"prompt_tokens": 10, "completion_tokens": 3},
                latency_ms=4,
                done=True,
            )
        else:
            yield ChatChunk(content="9")
            yield ChatChunk(
                usage={"prompt_tokens": 12, "completion_tokens": 1},
                latency_ms=5,
                done=True,
            )

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", fake_chat_stream)
    events = [event async for event in stream_agent_chat(context, "(1+2)*3")]
    assert any(event.startswith("event: tool_call") for event in events)
    assert any(
        '"output": "9"' in event
        for event in events
        if event.startswith("event: tool_result")
    )
    assert rounds == 2
    async with AsyncSessionLocal() as db:
        messages = list(
            (
                await db.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.id)
                )
            ).all()
        )
        logs = list(
            (
                await db.scalars(
                    select(ToolCallLog).where(
                        ToolCallLog.conversation_id == conversation_id
                    )
                )
            ).all()
        )
        assert [item.role for item in messages] == [
            "user",
            "assistant",
            "tool",
            "assistant",
        ]
        assert messages[2].content == "9" and messages[2].tool_call_id == "call_1"
        assert len(logs) == 1 and logs[0].success is True


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_chat_api_returns_named_sse_and_rejects_foreign_conversation(
    client, monkeypatch
):
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import ChatChunk
    from src.modules.agent.model import Agent
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.conversation.model import Conversation
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.user.model import User
    from src.utils.crypto_utils import encrypt
    from src.utils.jwt_utils import encode_jwt, verify_jwt
    from test.test_contract_consistency import contract_admin_headers

    headers = await contract_admin_headers()
    verify_jwt(headers["Authorization"].removeprefix("Bearer "))
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="runtime-api-provider",
            type="custom",
            endpoint="https://mock.example/v1",
            api_key=encrypt("mock"),
        )
        db.add(provider)
        await db.flush()
        model = LLMModel(
            name="runtime API model",
            model_id="runtime-api-model",
            provider_id=provider.id,
            capabilities="streaming",
            context_length=10000,
            status="available",
            input_price=0,
            output_price=0,
            currency="CNY",
        )
        db.add(model)
        await db.flush()
        agent = Agent(
            name="runtime-api-agent",
            type="conversation",
            model_id=model.id,
            config=AgentConfigSchema().model_dump(),
        )
        db.add(agent)
        other = User(
            username="runtime-other",
            email="runtime-other@example.com",
            hashed_password="x",
            is_superuser=False,
        )
        db.add(other)
        await db.flush()
        foreign = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v0.1",
            user_id=other.id,
            source="debug",
            title="foreign",
            status="active",
            tags=[],
        )
        db.add(foreign)
        await db.commit()
        agent_id, foreign_id, other_id = agent.id, foreign.id, other.id

    async def fake_stream(*_args, **_kwargs):
        yield ChatChunk(content="streamed")
        yield ChatChunk(
            usage={"prompt_tokens": 2, "completion_tokens": 1}, latency_ms=4, done=True
        )

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", fake_stream)
    response = await client.post(
        f"/api/v1/agents/{agent_id}/chat",
        headers=headers,
        json={"message": "hello", "use_draft": True},
    )
    assert response.status_code == 200
    assert (
        "event: conversation" in response.text
        and "event: token" in response.text
        and "event: done" in response.text
    )
    rejected = await client.post(
        f"/api/v1/agents/{agent_id}/chat",
        headers=headers,
        json={"message": "hello", "conversation_id": foreign_id},
    )
    assert rejected.json()["code"] == 45008
    no_permission = await client.post(
        f"/api/v1/agents/{agent_id}/chat",
        headers={"Authorization": f"Bearer {encode_jwt({'sub': str(other_id)})}"},
        json={"message": "hello"},
    )
    assert no_permission.status_code == 403


@pytest.mark.asyncio(loop_scope="session")
async def test_demo_agent_and_builtin_tools_seed_idempotently():
    from sqlalchemy import select

    from scripts.seed_demo import seed_agent_demo
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent, AgentVersion
    from src.modules.knowledge.model import KnowledgeBase
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.tool.model import Tool

    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="agent-seed-provider",
            type="deepseek",
            endpoint="https://mock.example/v1",
            api_key="encrypted",
        )
        db.add(provider)
        await db.flush()
        db.add(
            LLMModel(
                name="Seed DeepSeek",
                model_id="deepseek-flash",
                provider_id=provider.id,
                capabilities="function_call,streaming",
                status="available",
                input_price=0,
                output_price=0,
                currency="CNY",
                is_default=True,
            )
        )
        db.add(KnowledgeBase(name="辰光平台使用手册", embedding_dim=1024))
        await db.commit()
    assert await seed_agent_demo() == (1, 1)
    assert await seed_agent_demo() == (0, 0)
    async with AsyncSessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.name == "平台助手"))
        versions = list(
            (
                await db.scalars(
                    select(AgentVersion).where(AgentVersion.agent_id == agent.id)
                )
            ).all()
        )
        current_tools = list(
            (
                await db.scalars(
                    select(Tool).where(Tool.id.in_(agent.config["tool_ids"]))
                )
            ).all()
        )
        demo_http = await db.scalar(select(Tool).where(Tool.name == "github_zen"))
        assert (
            agent.config["rag_enabled"] is True
            and agent.config["tools_enabled"] is True
        )
        assert len(versions) == 1 and versions[0].is_current is True
        assert {tool.name for tool in current_tools} >= {
            "calculator",
            "get_current_time",
        }
        assert demo_http.status == "disabled" and demo_http.type == "http_api"


@pytest.mark.asyncio(loop_scope="session")
async def test_published_configuration_is_required_when_use_draft_is_false():
    from src.core.exceptions import BizException
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import prepare_agent_chat
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="runtime-version-user",
            email="runtime-version@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(
            name="unpublished-agent",
            type="conversation",
            model_id=None,
            config=AgentConfigSchema().model_dump(),
        )
        db.add_all([user, agent])
        await db.commit()
        with pytest.raises(BizException) as error:
            await prepare_agent_chat(
                db,
                agent.id,
                user.id,
                message="test",
                conversation_id=None,
                use_draft=False,
            )
        assert error.value.code == 45006


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_seven_day_statistics_aggregate_messages():
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.agent.service import AgentService
    from src.modules.conversation.model import Conversation, Message
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        user = User(
            username="runtime-stats-user",
            email="runtime-stats@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="runtime-stats-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        conversation = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=user.id,
            source="debug",
            title="stats",
            status="completed",
            tags=[],
        )
        db.add(conversation)
        await db.flush()
        db.add_all(
            [
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content="ok",
                    status="success",
                ),
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content="error",
                    status="error",
                ),
            ]
        )
        await db.flush()
        await db.refresh(agent)
        result = await AgentService(db)._to_read(agent)
        assert result.call_count_7d == 2 and result.success_rate == 50
