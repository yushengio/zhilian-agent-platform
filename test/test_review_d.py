from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from scripts.seed_demo import seed_demo
from src.core.config import Settings
from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import calculate_cost
from src.modules.api_key.model import ApiKey  # noqa: F401
from src.modules.model.model import LLMModel


def test_d1_default_configuration_uses_flash():
    assert Settings.model_fields["DEEPSEEK_MODEL"].default == "deepseek-flash"
    example = Path(".env.example").read_text(encoding="utf-8")
    assert "DEEPSEEK_MODEL=deepseek-flash" in example


@pytest.mark.asyncio(loop_scope="session")
async def test_d1_seed_prices_and_capabilities_survive_rerun():
    assert await seed_demo() == (1, 2)
    assert await seed_demo() == (0, 0)
    expected = {
        "deepseek-flash": (Decimal("0.002"), Decimal("0.008"), True),
        "deepseek-v4-pro": (Decimal("0.009"), Decimal("0.027"), False),
    }
    async with AsyncSessionLocal() as db:
        models = (await db.scalars(select(LLMModel))).all()
        assert {model.model_id for model in models} == set(expected)
        for model in models:
            input_price, output_price, default = expected[model.model_id]
            assert model.input_price == input_price
            assert model.output_price == output_price
            assert model.currency == "CNY"
            assert model.context_length == 1_000_000
            assert model.capabilities == "function_call,streaming"
            assert model.is_default is default
            assert (
                calculate_cost(1000, 1000, model.input_price, model.output_price)
                == input_price + output_price
            )


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio(loop_scope="session")
async def test_d1_flash_without_reasoning_disables_default_thinking(
    monkeypatch, stream
):
    import json

    import httpx2

    from src.infra import llm_client
    from test.test_llm_clients import install_openai_mock, make_target

    target = make_target()
    target.model_name = "deepseek-flash"

    def handler(request):
        body = json.loads(request.content)
        assert body["thinking"] == {"type": "disabled"}
        assert body["max_tokens"] == 20
        chunk = {
            "id": "review-flash",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "deepseek-flash",
            "choices": [
                {"index": 0, "delta": {"content": "ok"}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
        }
        if stream:
            return httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
            )
        chunk["object"] = "chat.completion"
        chunk["choices"][0]["message"] = {"role": "assistant", "content": "ok"}
        return httpx2.Response(200, json=chunk)

    install_openai_mock(monkeypatch, llm_client, handler)
    if stream:
        result = [
            chunk async for chunk in llm_client.chat_stream(target, [], max_tokens=20)
        ]
        assert "".join(chunk.content for chunk in result) == "ok"
    else:
        assert (await llm_client.chat(target, [], max_tokens=20)).content == "ok"


@pytest.mark.asyncio(loop_scope="session")
async def test_d1_truncated_tool_stream_stops_before_runtime_can_retry(monkeypatch):
    import json

    import httpx2

    from src.core.exceptions import BizException
    from src.infra import llm_client
    from test.test_llm_clients import install_openai_mock, make_target

    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        chunk = {
            "id": "truncated-tool",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "deepseek-flash",
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_current_time",
                                    "arguments": '{"timezone":"Asia/',
                                },
                            }
                        ]
                    },
                    "finish_reason": "length",
                }
            ],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "total_tokens": 120,
            },
        }
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    with pytest.raises(BizException) as error:
        async for _ in llm_client.chat_stream(make_target(), [], max_tokens=20):
            pass
    assert "工具参数" in error.value.message and "截断" in error.value.message
    assert len(requests) == 1
    from src.modules.usage.model import LLMUsageLog

    async with AsyncSessionLocal() as db:
        records = (await db.scalars(select(LLMUsageLog))).all()
        assert len(records) == 1
        assert records[0].total_tokens == 120
        assert records[0].status == "error"
        assert records[0].error_type == "output_limit"


def test_live_budget_rejects_large_request_before_sending():
    from test.live_budget import reserve_request

    budget = {"reserved": 0, "limit": 500}
    first = reserve_request(
        budget, {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 20}
    )
    assert first > 20
    before = budget["reserved"]
    with pytest.raises(RuntimeError, match="live"):
        reserve_request(
            budget,
            {"messages": [{"role": "user", "content": "x" * 500}], "max_tokens": 20},
        )
    assert budget["reserved"] == before


@pytest.mark.asyncio(loop_scope="session")
async def test_live_budget_guards_sdk_before_any_network_call(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from openai.resources.chat.completions import AsyncCompletions
    from openai.resources.embeddings import AsyncEmbeddings

    from test.conftest import enforce_live_token_budget

    chat_network = AsyncMock()
    embedding_network = AsyncMock()
    monkeypatch.setattr(AsyncCompletions, "create", chat_network)
    monkeypatch.setattr(AsyncEmbeddings, "create", embedding_network)
    request = SimpleNamespace(node=SimpleNamespace(get_closest_marker=lambda _: True))
    guard = enforce_live_token_budget.__wrapped__(
        request, None, {"used": 0, "reserved": 0, "limit": 500}, monkeypatch
    )
    await anext(guard)
    try:
        with pytest.raises(RuntimeError, match="live"):
            await AsyncCompletions.create(
                None, messages=[{"role": "user", "content": "x" * 500}], max_tokens=20
            )
        with pytest.raises(RuntimeError, match="live"):
            await AsyncEmbeddings.create(None, input=["x" * 500])
        chat_network.assert_not_awaited()
        embedding_network.assert_not_awaited()
    finally:
        with pytest.raises(StopAsyncIteration):
            await anext(guard)


@pytest.mark.parametrize("previous_rounds", [0, 1])
@pytest.mark.asyncio(loop_scope="session")
async def test_truncated_agent_round_preserves_message_and_sse_usage(
    monkeypatch, previous_rounds
):
    import json

    import httpx2

    from src.infra import llm_client
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
    from src.modules.conversation.model import Conversation, Message
    from src.modules.tool.builtins.registry import sync_builtins
    from src.modules.tool.model import Tool
    from src.modules.usage.model import LLMUsageLog
    from test.test_llm_clients import install_openai_mock
    from test.test_security import add_user

    user = await add_user("truncated-owner")
    await seed_demo()
    async with AsyncSessionLocal() as db:
        await sync_builtins(db)
        tool = await db.scalar(select(Tool).where(Tool.name == "get_current_time"))
        model = await db.scalar(select(LLMModel).where(LLMModel.is_default.is_(True)))
        agent = Agent(
            name="truncated",
            type="conversation",
            model_id=model.id,
            config={"max_tokens": 20, "tools_enabled": True, "tool_ids": [tool.id]},
        )
        db.add(agent)
        await db.commit()
        context = await prepare_agent_chat(
            db,
            agent.id,
            user.id,
            message="星期？",
            conversation_id=None,
            use_draft=True,
        )
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        complete = len(requests) <= previous_rounds
        chunk = {
            "id": "tool-round",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "deepseek-flash",
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_current_time",
                                    "arguments": "{}"
                                    if complete
                                    else '{"timezone":"Asia/',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls" if complete else "length",
                }
            ],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "total_tokens": 120,
            },
        }
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    events = [event async for event in stream_agent_chat(context, "星期？")]
    done = json.loads(
        next(
            event.split("data: ")[1]
            for event in events
            if event.startswith("event: done")
        )
    )
    assert done["status"] == "error"
    assert done["total_tokens"] == 120 * (previous_rounds + 1)
    assert Decimal(done["cost"]) == Decimal("0.000360") * (previous_rounds + 1)
    assert len(requests) == previous_rounds + 1
    async with AsyncSessionLocal() as db:
        messages = (
            await db.scalars(
                select(Message).where(Message.role == "assistant").order_by(Message.id)
            )
        ).all()
        assert [message.status for message in messages] == [
            "success"
        ] * previous_rounds + ["error"]
        assert all(
            message.prompt_tokens == 100
            and message.completion_tokens == 20
            and message.cost == Decimal("0.000360")
            for message in messages
        )
        conversation = await db.get(Conversation, context.conversation_id)
        assert conversation.total_tokens == done["total_tokens"]
        assert conversation.total_cost == Decimal(done["cost"])
        assert len((await db.scalars(select(LLMUsageLog))).all()) == previous_rounds + 1
