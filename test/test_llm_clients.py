import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from src.infra.llm_client import LLMTarget, calculate_cost
from src.modules.usage.model import LLMUsageLog
from src.modules.usage.service import UsageContext, record_usage
from src.utils.crypto_utils import encrypt


def make_target() -> LLMTarget:
    return LLMTarget(
        provider_id=4,
        provider_type="deepseek",
        base_url="https://mock.example/v1",
        api_key="not-a-real-key",
        model_db_id=7,
        model_name="demo-chat",
        input_price=Decimal("0.002"),
        output_price=Decimal("0.004"),
        currency="CNY",
        capabilities=["function_call", "streaming"],
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_fake_stream_emits_incremental_text_chunks(monkeypatch):
    import src.infra.llm_client as llm_client
    from src.core.config import get_settings

    async def fake_record_usage(*_args, **_kwargs):
        return None

    monkeypatch.setattr(get_settings(), "LLM_FAKE_MODE", True)
    monkeypatch.setattr(llm_client, "record_usage", fake_record_usage)
    chunks = [
        chunk.content
        async for chunk in llm_client.chat_stream(make_target(), [])
        if chunk.content
    ]
    assert len(chunks) > 1
    assert all(len(chunk) == 1 for chunk in chunks)
    assert "".join(chunks) == "这是辰光 Agent 平台的本地测试回答。"


def install_openai_mock(monkeypatch, module, handler):
    import httpx2
    from openai import AsyncOpenAI

    if hasattr(module, "DefaultAsyncHttpxClient"):
        monkeypatch.setattr(
            module,
            "DefaultAsyncHttpxClient",
            lambda **kwargs: httpx2.AsyncClient(
                transport=httpx2.MockTransport(handler), **kwargs
            ),
        )
        monkeypatch.setattr(module, "AsyncOpenAI", AsyncOpenAI)
    else:
        monkeypatch.setattr(
            module,
            "AsyncOpenAI",
            lambda **kwargs: AsyncOpenAI(
                **kwargs,
                http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
            ),
        )


def test_llm_target_and_decimal_cost_calculation():
    target = LLMTarget(
        provider_id=1,
        provider_type="deepseek",
        base_url="https://api.example.test/v1",
        api_key="mock-key",
        model_db_id=2,
        model_name="demo-chat",
        input_price=Decimal("0.002"),
        output_price=Decimal("0.004"),
        currency="CNY",
        capabilities=["function_call", "streaming"],
    )
    assert calculate_cost(
        1500, 500, target.input_price, target.output_price
    ) == Decimal("0.005000")


def test_embedding_rejects_empty_strings(monkeypatch):
    from src.infra.embedding_client import embed_texts

    with pytest.raises(ValueError, match="空字符串"):
        import asyncio

        asyncio.run(embed_texts(["ok", " "], source="embedding_query"))


@pytest.mark.asyncio(loop_scope="session")
async def test_non_stream_chat_records_usage_and_decimal_cost(monkeypatch):
    import httpx2

    from src.infra import llm_client
    from src.infra.database import AsyncSessionLocal

    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == "demo-chat"
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1,
                "model": "demo-chat",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "hello"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1500,
                    "completion_tokens": 500,
                    "total_tokens": 2000,
                },
            },
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    result = await llm_client.chat(
        make_target(), [{"role": "user", "content": "hello"}], source="model_test"
    )
    assert result.content == "hello"
    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(LLMUsageLog).where(LLMUsageLog.source == "model_test")
        )
        assert row.prompt_tokens == 1500 and row.completion_tokens == 500
        assert row.cost == Decimal("0.005000")


@pytest.mark.asyncio(loop_scope="session")
async def test_missing_usage_is_estimated_and_unsupported_tools_are_omitted(
    monkeypatch,
):
    from dataclasses import replace

    import httpx2

    from src.infra import llm_client
    from src.infra.database import AsyncSessionLocal

    def handler(request):
        body = json.loads(request.content)
        assert "tools" not in body
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-no-usage",
                "object": "chat.completion",
                "created": 1,
                "model": "demo-chat",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    target = replace(make_target(), capabilities=["streaming"])
    result = await llm_client.chat(
        target,
        [{"role": "user", "content": "question"}],
        tools=[{"type": "function", "function": {"name": "lookup"}}],
    )
    assert result.usage_estimated is True
    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(LLMUsageLog).where(LLMUsageLog.model_name == "demo-chat")
        )
        assert row.usage_estimated is True


@pytest.mark.asyncio(loop_scope="session")
async def test_rate_limit_retries_twice_then_records_error(monkeypatch):
    from unittest.mock import AsyncMock

    import httpx2

    from src.core.exceptions import BizException
    from src.infra import llm_client
    from src.infra.database import AsyncSessionLocal

    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        if calls < 3:
            return httpx2.Response(429, json={"error": {"message": "rate limited"}})
        return httpx2.Response(
            200,
            json={
                "id": "ok",
                "object": "chat.completion",
                "created": 1,
                "model": "demo-chat",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    monkeypatch.setattr(llm_client.asyncio, "sleep", AsyncMock())
    assert (
        await llm_client.chat(make_target(), [{"role": "user", "content": "x"}])
    ).content == "ok"
    assert calls == 3

    calls = 0

    def temporarily_unavailable(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx2.Response(503, json={"error": {"message": "unavailable"}})
        return httpx2.Response(
            200,
            json={
                "id": "ok",
                "object": "chat.completion",
                "created": 1,
                "model": "demo-chat",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    install_openai_mock(monkeypatch, llm_client, temporarily_unavailable)
    assert (
        await llm_client.chat(make_target(), [{"role": "user", "content": "x"}])
    ).content == "ok"
    assert calls == 2

    calls = 0

    def always_limited(request):
        nonlocal calls
        calls += 1
        return httpx2.Response(429, json={"error": {"message": "rate limited"}})

    install_openai_mock(monkeypatch, llm_client, always_limited)
    with pytest.raises(BizException) as error:
        await llm_client.chat(
            make_target(), [{"role": "user", "content": "x"}], source="provider_test"
        )
    assert "限流或额度不足" in error.value.message
    assert calls == 3
    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(LLMUsageLog).where(LLMUsageLog.source == "provider_test")
        )
        assert row.status == "error" and row.error_type == "rate_limit"


@pytest.mark.asyncio(loop_scope="session")
async def test_stream_does_not_retry_after_first_content_chunk(monkeypatch):
    from types import SimpleNamespace

    from src.core.exceptions import BizException
    from src.infra import llm_client

    attempts = 0

    def fake_client(target, timeout):
        nonlocal attempts
        attempts += 1

        async def response_stream():
            yield SimpleNamespace(
                usage=None,
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content="started", reasoning_content=None, tool_calls=None
                        )
                    )
                ],
            )
            raise RuntimeError("downstream error")

        class Completions:
            async def create(self, **kwargs):
                return response_stream()

        class FakeClient:
            chat = SimpleNamespace(completions=Completions())

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

        return FakeClient()

    monkeypatch.setattr(llm_client, "_client", fake_client)
    stream = llm_client.chat_stream(make_target(), [{"role": "user", "content": "x"}])
    assert (await anext(stream)).content == "started"
    with pytest.raises(BizException):
        await anext(stream)
    assert attempts == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_stream_chat_assembles_tool_calls_and_usage(monkeypatch):
    import httpx2

    from src.infra import llm_client

    events = [
        {
            "id": "s1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "demo-chat",
            "choices": [
                {"index": 0, "delta": {"content": "Hi"}, "finish_reason": None}
            ],
        },
        {
            "id": "s1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "demo-chat",
            "choices": [
                {
                    "index": 0,
                    "delta": {"reasoning_content": "think"},
                    "finish_reason": None,
                }
            ],
        },
        {
            "id": "s1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "demo-chat",
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "lookup", "arguments": '{"q":'},
                            }
                        ]
                    },
                    "finish_reason": None,
                }
            ],
        },
        {
            "id": "s1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "demo-chat",
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [{"index": 0, "function": {"arguments": '"x"}'}}]
                    },
                    "finish_reason": "tool_calls",
                }
            ],
        },
        {
            "id": "s1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "demo-chat",
            "choices": [],
            "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5},
        },
    ]
    payload = (
        "".join(f"data: {json.dumps(event)}\n\n" for event in events)
        + "data: [DONE]\n\n"
    )

    def handler(request):
        body = json.loads(request.content)
        assert body["stream_options"] == {"include_usage": True}
        assert "tools" in body
        return httpx2.Response(
            200, content=payload, headers={"content-type": "text/event-stream"}
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    chunks = [
        chunk
        async for chunk in llm_client.chat_stream(
            make_target(),
            [{"role": "user", "content": "find"}],
            tools=[{"type": "function", "function": {"name": "lookup"}}],
        )
    ]
    assert chunks[0].content == "Hi"
    assert any(chunk.reasoning_content == "think" for chunk in chunks)
    assert chunks[-1].usage == {
        "prompt_tokens": 2,
        "completion_tokens": 3,
        "total_tokens": 5,
    }
    assert chunks[-1].tool_calls[0]["function"] == {
        "name": "lookup",
        "arguments": '{"q":"x"}',
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_stream_without_usage_estimates_tokens(monkeypatch):
    import httpx2

    from src.infra import llm_client

    event = {
        "id": "s2",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "demo-chat",
        "choices": [
            {"index": 0, "delta": {"content": "answer"}, "finish_reason": "stop"}
        ],
    }
    payload = f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n"
    install_openai_mock(
        monkeypatch,
        llm_client,
        lambda request: httpx2.Response(
            200, content=payload, headers={"content-type": "text/event-stream"}
        ),
    )
    chunks = [
        chunk
        async for chunk in llm_client.chat_stream(
            make_target(), [{"role": "user", "content": "question"}]
        )
    ]
    assert chunks[-1].usage_estimated is True
    assert chunks[-1].usage["total_tokens"] > 0


@pytest.mark.asyncio(loop_scope="session")
async def test_embedding_batches_preserve_order_and_validate_dimensions(monkeypatch):
    import httpx2

    from src.core.config import get_settings
    from src.infra import embedding_client

    settings = get_settings()
    monkeypatch.setattr(settings, "EMBEDDING_BATCH_SIZE", 2)
    monkeypatch.setattr(settings, "EMBEDDING_DIM", 3)
    requests = []

    def handler(request):
        body = json.loads(request.content)
        requests.append(body["input"])
        return httpx2.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {
                        "object": "embedding",
                        "index": index,
                        "embedding": [float(index), 0.0, 1.0],
                    }
                    for index, _ in enumerate(body["input"])
                ],
                "model": "test-embedding",
                "usage": {
                    "prompt_tokens": len(body["input"]),
                    "total_tokens": len(body["input"]),
                },
            },
        )

    install_openai_mock(monkeypatch, embedding_client, handler)
    result = await embedding_client.embed_texts(
        ["one", "two", "three"], source="embedding_index"
    )
    assert requests == [["one", "two"], ["three"]]
    assert result.vectors == [[0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 0.0, 1.0]]
    assert result.total_tokens == 3

    def wrong_dimensions(request):
        return httpx2.Response(
            200,
            json={
                "object": "list",
                "data": [{"object": "embedding", "index": 0, "embedding": [1.0]}],
                "model": "test-embedding",
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            },
        )

    install_openai_mock(monkeypatch, embedding_client, wrong_dimensions)
    with pytest.raises(ValueError, match="向量维度不匹配"):
        await embedding_client.embed_texts(["bad"], source="embedding_index")


@pytest.mark.asyncio(loop_scope="session")
async def test_usage_write_survives_outer_transaction_rollback():
    from src.infra.database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                await record_usage(
                    UsageContext(source="agent_debug", model_name="rollback-test"),
                    kind="chat",
                )
                raise RuntimeError("force business rollback")
    except RuntimeError:
        pass
    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(LLMUsageLog).where(LLMUsageLog.model_name == "rollback-test")
        )
        assert row is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_cancelled_stream_records_cancelled_usage(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from src.infra import llm_client
    from src.infra.database import AsyncSessionLocal

    async def response_stream():
        delta = SimpleNamespace(content="part", reasoning_content=None, tool_calls=None)
        choice = SimpleNamespace(delta=delta)
        yield SimpleNamespace(usage=None, choices=[choice])
        await asyncio.Future()

    class Completions:
        async def create(self, **kwargs):
            return response_stream()

    class FakeClient:
        chat = SimpleNamespace(completions=Completions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    monkeypatch.setattr(llm_client, "_client", lambda target, timeout: FakeClient())
    stream = llm_client.chat_stream(
        make_target(), [{"role": "user", "content": "x"}], source="agent_debug"
    )
    first = await anext(stream)
    assert first.content == "part"
    await stream.aclose()
    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(LLMUsageLog).where(LLMUsageLog.source == "agent_debug")
        )
        assert row.status == "cancelled"


@pytest.mark.asyncio(loop_scope="session")
async def test_provider_test_connection_uses_models_endpoint_and_updates_status(
    monkeypatch,
):
    import httpx

    from src.infra.database import AsyncSessionLocal
    from src.modules.provider.model import ModelProvider
    from src.modules.provider.service import ProviderService

    async with AsyncSessionLocal() as session:
        provider = ModelProvider(
            name="probe-provider",
            type="custom",
            endpoint="https://provider.test/v1",
            api_key=encrypt("mock-key"),
        )
        session.add(provider)
        await session.commit()
        provider_id = provider.id

    def success_handler(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(
            200, json={"data": [{"id": f"model-{index}"} for index in range(25)]}
        )

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        "src.modules.provider.service.httpx.AsyncClient",
        lambda **kwargs: original_client(
            transport=httpx.MockTransport(success_handler), **kwargs
        ),
    )
    async with AsyncSessionLocal() as session:
        result = await ProviderService(session).test_connection(provider_id)
        assert result["success"] is True and len(result["models"]) == 20
        provider = await session.get(ModelProvider, provider_id)
        assert provider.status == "connected"

    def failure_handler(request):
        return httpx.Response(401, json={"error": "unauthorized"})

    monkeypatch.setattr(
        "src.modules.provider.service.httpx.AsyncClient",
        lambda **kwargs: original_client(
            transport=httpx.MockTransport(failure_handler), **kwargs
        ),
    )
    async with AsyncSessionLocal() as session:
        result = await ProviderService(session).test_connection(provider_id)
        assert result["success"] is False and "认证失败" in result["message"]
        assert (await session.get(ModelProvider, provider_id)).status == "error"


@pytest.mark.asyncio(loop_scope="session")
async def test_seed_demo_is_idempotent_and_keeps_api_key_encrypted():
    from scripts.seed_demo import seed_demo
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.utils.crypto_utils import decrypt

    assert await seed_demo() == (1, 2)
    assert await seed_demo() == (0, 0)
    async with AsyncSessionLocal() as session:
        provider = await session.scalar(
            select(ModelProvider).where(ModelProvider.name == "DeepSeek")
        )
        assert provider.api_key != get_settings().DEEPSEEK_API_KEY
        assert decrypt(provider.api_key) == get_settings().DEEPSEEK_API_KEY
        models = list(
            (
                await session.scalars(
                    select(LLMModel).where(LLMModel.provider_id == provider.id)
                )
            ).all()
        )
        assert {model.model_id for model in models} == {
            "deepseek-flash",
            "deepseek-v4-pro",
        }


@pytest.mark.asyncio(loop_scope="session")
async def test_chat_stream_sse_history_is_user_scoped(client, monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import ChatChunk
    from src.modules.chat import api as chat_api
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.utils.crypto_utils import encrypt
    from test.test_security import add_user, token_for

    async with AsyncSessionLocal() as session:
        provider = ModelProvider(
            name="chat-test-provider",
            type="custom",
            endpoint="https://mock.example/v1",
            api_key=encrypt("test-key"),
        )
        session.add(provider)
        await session.flush()
        model = LLMModel(
            name="Chat test",
            model_id="chat-test",
            provider_id=provider.id,
            capabilities="streaming",
            status="available",
        )
        session.add(model)
        await session.commit()
        model_id = model.id

    captured_messages = []

    async def fake_stream(target, messages, **kwargs):
        captured_messages.append(messages)
        yield ChatChunk(content="answer")
        yield ChatChunk(
            usage={"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
            latency_ms=12,
            done=True,
        )

    monkeypatch.setattr(chat_api, "chat_stream", fake_stream)
    user = await add_user("chat-owner", superuser=True)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    first = await client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"message": "first", "model_id": model_id, "system_prompt": "help"},
    )
    assert first.status_code == 200
    assert "text/event-stream" in first.headers["content-type"]
    assert "Cache-Control" in first.headers and "X-Accel-Buffering" in first.headers
    assert (
        '"content": "answer"' in first.text
        and '"prompt_tokens": 3' in first.text
        and "data: [DONE]" in first.text
    )
    first_event = json.loads(
        next(
            line[6:]
            for line in first.text.splitlines()
            if line.startswith("data: {") and "conversation_id" in line
        )
    )
    conversation_id = first_event["conversation_id"]

    second = await client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={
            "message": "second",
            "model_id": model_id,
            "conversation_id": conversation_id,
        },
    )
    assert second.status_code == 200
    assert [message["content"] for message in captured_messages[-1]] == [
        "help",
        "first",
        "answer",
        "second",
    ]

    other_user = await add_user("chat-foreign", superuser=True)
    foreign = await client.post(
        "/api/v1/chat/stream",
        headers={"Authorization": f"Bearer {token_for(other_user)}"},
        json={
            "message": "private",
            "model_id": model_id,
            "conversation_id": conversation_id,
        },
    )
    foreign_event = json.loads(
        next(
            line[6:]
            for line in foreign.text.splitlines()
            if line.startswith("data: {") and "conversation_id" in line
        )
    )
    assert foreign_event["conversation_id"] != conversation_id
    assert [message["content"] for message in captured_messages[-1]] == ["private"]


@pytest.mark.asyncio(loop_scope="session")
async def test_chat_permission_and_invalid_model_fail_before_sse(client):
    from test.test_security import add_user, token_for

    user = await add_user("no-chat-permission")
    denied = await client.post(
        "/api/v1/chat/stream",
        headers={"Authorization": f"Bearer {token_for(user)}"},
        json={"message": "hi", "model_id": 999999},
    )
    assert denied.status_code == 403
    admin = await add_user("chat-invalid-model", superuser=True)
    invalid = await client.post(
        "/api/v1/chat/stream",
        headers={"Authorization": f"Bearer {token_for(admin)}"},
        json={"message": "hi", "model_id": 999999},
    )
    assert invalid.status_code == 200
    assert invalid.json()["code"] == 41003
    assert "text/event-stream" not in invalid.headers.get("content-type", "")


@pytest.mark.asyncio(loop_scope="session")
async def test_resolve_target_checks_model_and_provider_types():
    from src.core.exceptions import BizException
    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import resolve_target
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.utils.crypto_utils import encrypt

    async with AsyncSessionLocal() as session:
        provider = ModelProvider(
            name="resolve-provider",
            type="deepseek",
            endpoint="https://mock.example/v1",
            api_key=encrypt("mock-api-key"),
        )
        session.add(provider)
        await session.flush()
        model = LLMModel(
            name="Resolvable",
            model_id="resolve-model",
            provider_id=provider.id,
            input_price=0.25,
            output_price=0.5,
            currency="CNY",
            capabilities="function_call,streaming",
        )
        session.add(model)
        await session.commit()
        model_id = model.id
    async with AsyncSessionLocal() as session:
        target = await resolve_target(session, model_id)
        assert target.api_key == "mock-api-key"
        assert target.capabilities == ["function_call", "streaming"]
        model = await session.get(LLMModel, model_id)
        model.status = "unavailable"
        await session.commit()
    async with AsyncSessionLocal() as session:
        with pytest.raises(BizException) as unavailable:
            await resolve_target(session, model_id)
        assert "不可用" in unavailable.value.message
        model = await session.get(LLMModel, model_id)
        model.status = "available"
        provider = await session.get(ModelProvider, model.provider_id)
        provider.type = "anthropic"
        await session.commit()
    async with AsyncSessionLocal() as session:
        with pytest.raises(BizException) as unsupported:
            await resolve_target(session, model_id)
        assert "暂不支持" in unsupported.value.message
