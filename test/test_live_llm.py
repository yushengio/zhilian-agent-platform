import os

import pytest
from sqlalchemy import select


@pytest.mark.live
@pytest.mark.asyncio(loop_scope="session")
async def test_live_deepseek_chat_stream_and_embedding():
    from scripts.seed_demo import seed_demo
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal
    from src.infra.embedding_client import embed_texts
    from src.infra.llm_client import chat, chat_stream, resolve_target
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.provider.service import ProviderService
    from src.modules.usage.model import LLMUsageLog

    # 移除自动化测试的 mock key 覆盖，读取本机配置但不输出密钥。
    os.environ.pop("DEEPSEEK_API_KEY", None)
    get_settings.cache_clear()
    settings = get_settings()
    if not settings.DEEPSEEK_API_KEY:
        pytest.fail("live 验收需要在本机 .env 配置 DEEPSEEK_API_KEY")
    await seed_demo()
    async with AsyncSessionLocal() as session:
        provider = await session.scalar(
            select(ModelProvider).where(ModelProvider.name == "DeepSeek")
        )
        connectivity = await ProviderService(session).test_connection(provider.id)
        assert connectivity["success"] is True
        model = await session.scalar(
            select(LLMModel).where(LLMModel.model_id == "deepseek-flash")
        )
        target = await resolve_target(session, model.id)
        print(
            f"Live provider test: success, latency_ms={connectivity['latency_ms']}, models={len(connectivity['models'])}"
        )

    result = await chat(
        target,
        [{"role": "user", "content": "你好"}],
        max_tokens=20,
        source="model_test",
    )
    assert result.content
    streamed = []
    async for chunk in chat_stream(
        target,
        [{"role": "user", "content": "你好"}],
        max_tokens=20,
        source="model_test",
    ):
        streamed.append(chunk)
    assert "".join(chunk.content for chunk in streamed)

    embedded = await embed_texts(["你好"], source="embedding_query")
    assert len(embedded.vectors) == 1
    assert len(embedded.vectors[0]) == settings.EMBEDDING_DIM
    stream_usage = (
        next((chunk.usage for chunk in reversed(streamed) if chunk.usage), None) or {}
    )
    total_tokens = (
        result.prompt_tokens
        + result.completion_tokens
        + stream_usage.get("total_tokens", 0)
        + embedded.total_tokens
    )
    assert total_tokens <= 500
    async with AsyncSessionLocal() as session:
        chat_logs = list(
            (
                await session.scalars(
                    select(LLMUsageLog).where(
                        LLMUsageLog.source == "model_test",
                        LLMUsageLog.model_id == model.id,
                    )
                )
            ).all()
        )
        embedding_logs = list(
            (
                await session.scalars(
                    select(LLMUsageLog).where(
                        LLMUsageLog.source == "embedding_query",
                    )
                )
            ).all()
        )
        assert len(chat_logs) == 2
        assert len(embedding_logs) == 1
    print(
        "Live token usage: "
        f"chat={result.prompt_tokens + result.completion_tokens}, "
        f"stream={stream_usage.get('total_tokens', 0)}, embedding={embedded.total_tokens}, total={total_tokens}"
    )
