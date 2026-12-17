"""压测mock协议与SSE统计契约，全部本地合成。"""

import json

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio(loop_scope="session")
async def test_mock_completion_stream_usage_tool_round_and_embedding(monkeypatch):
    from scripts.loadtest.mock_llm import app, config

    monkeypatch.setattr(config, "first_token_ms", 0)
    monkeypatch.setattr(config, "tokens_per_second", 100000)
    monkeypatch.setattr(config, "output_tokens", 3)
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://mock"
    ) as client:
        body = {
            "model": "mock",
            "messages": [{"role": "user", "content": "hello"}],
            "stream": True,
        }
        response = await client.post("/v1/chat/completions", json=body)
        frames = [
            json.loads(line[6:])
            for line in response.text.splitlines()
            if line.startswith("data: {")
        ]
        assert (
            sum(
                bool(f["choices"] and f["choices"][0]["delta"].get("content"))
                for f in frames
            )
            == 3
        )
        assert (
            frames[-1]["usage"]["completion_tokens"] == 3 and "[DONE]" in response.text
        )
        body["stream"] = False
        assert (await client.post("/v1/chat/completions", json=body)).json()["usage"][
            "completion_tokens"
        ] == 3
        body["tools"] = [
            {
                "type": "function",
                "function": {"name": "calculator", "parameters": {"type": "object"}},
            }
        ]
        body["messages"][0]["content"] = "loadtest:S2"
        tool = (await client.post("/v1/chat/completions", json=body)).json()["choices"][
            0
        ]["message"]
        assert tool["tool_calls"][0]["function"]["name"] == "calculator"
        body["messages"].append(
            {"role": "tool", "content": "3", "tool_call_id": "mock-tool"}
        )
        assert (
            "tool_calls"
            not in (await client.post("/v1/chat/completions", json=body)).json()[
                "choices"
            ][0]["message"]
        )
        vectors = (
            await client.post(
                "/v1/embeddings",
                json={"model": "mock", "input": ["a", "b"], "dimensions": 4},
            )
        ).json()
        assert len(vectors["data"]) == 2 and len(vectors["data"][0]["embedding"]) == 4


def test_metrics_count_failed_requests_and_percentiles_separately():
    from scripts.loadtest.run_load import summarize

    records = [
        {"success": True, "first_byte_ms": 10, "first_content_ms": 20, "total_ms": 100},
        {"success": True, "first_byte_ms": 20, "first_content_ms": 40, "total_ms": 200},
        {
            "success": False,
            "first_byte_ms": 1,
            "first_content_ms": None,
            "total_ms": 1,
            "error": "http_429",
        },
    ]
    report = summarize(records, 2)
    assert report["requests"] == 3 and report["successful"] == 2
    assert report["success_rate"] == pytest.approx(2 / 3 * 100)
    assert report["completed_per_second"] == 1 and report["errors"] == {"http_429": 1}
    assert report["first_content_ms"]["p50"] == 30
    assert report["total_ms"]["p50"] == 150


@pytest.mark.asyncio(loop_scope="session")
async def test_request_reader_counts_real_done_and_sse_error_without_exposing_keys():
    import httpx

    from scripts.loadtest.run_load import one_request

    async def handler(request):
        if request.url.path.endswith("/bad"):
            return httpx.Response(
                200,
                text='event: error\ndata: {"message":"synthetic"}\n\n',
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(
            200,
            text='event: conversation\ndata: {"conversation_id":1}\n\nevent: token\ndata: {"delta":"好"}\n\nevent: done\ndata: {}\n\n',
            headers={"content-type": "text/event-stream"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        good = await one_request(
            client, "http://mock/good", "cg_live_synthetic", "S1", 1
        )
        bad = await one_request(client, "http://mock/bad", "cg_live_synthetic", "S1", 2)
    assert good["success"] and good["done"] and good["conversation_id"] == 1
    assert not bad["success"] and bad["error"] == "sse_error"
    assert "cg_live" not in json.dumps([good, bad])


@pytest.mark.asyncio(loop_scope="session")
async def test_mock_error_rate_can_reproduce_service_failures(monkeypatch):
    from scripts.loadtest.mock_llm import app, config

    monkeypatch.setattr(config, "error_rate", 1)
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://mock"
    ) as client:
        response = await client.post("/v1/chat/completions", json={"messages": []})
    assert response.status_code == 503


def test_settings_env_source_precedes_dotenv_source_without_reading_file():
    from pydantic_settings import BaseSettings

    def init_source():
        return {"value": "init"}

    def env_source():
        return {"value": "env"}

    def dotenv_source():
        return {"value": "dotenv"}

    def file_source():
        return {"value": "file"}

    sources = BaseSettings.settings_customise_sources(
        BaseSettings, init_source, env_source, dotenv_source, file_source
    )
    assert sources == (init_source, env_source, dotenv_source, file_source)


@pytest.mark.asyncio(loop_scope="session")
async def test_loadtest_prepare_is_idempotent_and_cleanup_keeps_unrelated_rows(
    tmp_path,
):
    from sqlalchemy import func, select

    from scripts.loadtest.prepare import cleanup, prepare
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.api_key.model import ApiKey
    from src.modules.provider.model import ModelProvider

    async with AsyncSessionLocal() as db:
        db.add(Agent(name="unrelated-kept", type="conversation", config={}))
        await db.commit()
    manifest = tmp_path / "manifest.json"
    first = await prepare(manifest, key_count=2)
    secrets = manifest.read_text(encoding="utf-8")
    second = await prepare(manifest, key_count=2)
    assert first == second and manifest.read_text(encoding="utf-8") == secrets
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(ApiKey)) == 2
    await cleanup()
    async with AsyncSessionLocal() as db:
        assert list((await db.scalars(select(Agent.name))).all()) == ["unrelated-kept"]
        assert await db.scalar(select(func.count()).select_from(ModelProvider)) == 0
