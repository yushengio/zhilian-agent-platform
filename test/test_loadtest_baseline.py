"""独立手写基线：不能复用平台runtime。"""

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("scene", ["E1", "E2"])
async def test_manual_baseline_stream_tools_history_and_rag(
    tmp_path, scene, monkeypatch
):
    import httpx2
    from openai import AsyncOpenAI

    from scripts.loadtest.baseline.app import create_app
    from scripts.loadtest.mock_llm import app as mock_app
    from scripts.loadtest.mock_llm import config

    monkeypatch.setattr(config, "first_token_ms", 0)
    monkeypatch.setattr(config, "tokens_per_second", 100000)
    monkeypatch.setattr(config, "output_tokens", 3)

    async def handler(request):
        async with AsyncClient(
            transport=ASGITransport(mock_app), base_url="http://mock"
        ) as network:
            response = await network.post(
                "/v1/chat/completions",
                content=request.content,
                headers={"Content-Type": "application/json"},
            )
            return httpx2.Response(
                response.status_code,
                content=response.content,
                headers=dict(response.headers),
            )

    llm = AsyncOpenAI(
        api_key="synthetic",
        base_url="http://mock/v1",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    app = create_app(
        tmp_path / "manual.sqlite",
        model_url="http://mock/v1",
        tool_url="http://mock/weather",
        transport=ASGITransport(mock_app),
        llm_client=llm,
    )
    async with AsyncClient(
        transport=ASGITransport(app), base_url="http://baseline"
    ) as client:
        if scene == "E2":
            assert (
                await client.post(
                    "/knowledge", json={"text": "辰光平台支持知识检索和工具调用。"}
                )
            ).status_code == 200
        response = await client.post(
            f"/agents/{scene}/chat", json={"message": "辰光平台天气"}
        )
        assert "event: token" in response.text and "event: done" in response.text
        history = (await client.get("/conversations/1")).json()
        assert [m["role"] for m in history["messages"]] == [
            "user",
            "assistant",
            "tool",
            "assistant",
        ]
        assert (
            history["tool_logs"][0]["success"]
            and history["tool_logs"][0]["output"]["temperature"] == 20
        )
        if scene == "E2":
            assert "辰光平台" in history["retrieved"][0]

    await llm.close()
