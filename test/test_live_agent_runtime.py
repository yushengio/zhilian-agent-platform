import os

import pytest
from sqlalchemy import select


@pytest.mark.live
@pytest.mark.asyncio(loop_scope="session")
async def test_live_platform_agent_calls_current_time_tool():
    from scripts.seed_admin import seed_admin
    from scripts.seed_demo import seed_agent_demo, seed_demo
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
    from src.modules.knowledge.model import KnowledgeBase
    from src.modules.tool.model import Tool
    from src.modules.user.model import User

    os.environ.pop("DEEPSEEK_API_KEY", None)
    get_settings.cache_clear()
    settings = get_settings()
    if not settings.DEEPSEEK_API_KEY:
        pytest.fail("live 验收需要在本机 .env 配置 DEEPSEEK_API_KEY")
    await seed_admin()
    await seed_demo()
    async with AsyncSessionLocal() as db:
        if (
            await db.scalar(
                select(KnowledgeBase.id).where(KnowledgeBase.name == "辰光平台使用手册")
            )
            is None
        ):
            db.add(
                KnowledgeBase(
                    name="辰光平台使用手册",
                    embedding_model=settings.EMBEDDING_MODEL,
                    embedding_dim=settings.EMBEDDING_DIM,
                )
            )
            await db.commit()
    await seed_agent_demo()

    async with AsyncSessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.name == "平台助手"))
        user = await db.scalar(
            select(User).where(User.username == settings.ADMIN_USERNAME)
        )
        current_time_tool = await db.scalar(
            select(Tool).where(Tool.name == "get_current_time")
        )
        # 用无参调用压缩工具参数；内置工具仍真实执行默认时区。
        current_time_tool.function_definition = {
            "name": "get_current_time",
            "description": "获取当前星期",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        }
        agent.config = {
            **agent.config,
            "rag_enabled": False,
            "tools_enabled": True,
            "tool_ids": [current_time_tool.id],
            "max_tokens": 50,
            "timeout": 60,
            "system_prompt": "调用 get_current_time({}) 一次，然后只回答星期。",
        }
        await db.commit()
        context = await prepare_agent_chat(
            db,
            agent.id,
            user.id,
            message="今天星期几？",
            conversation_id=None,
            use_draft=True,
        )
    events = [event async for event in stream_agent_chat(context, "今天星期几？")]
    # 失败时保留测试事件帮助离线定位截断、参数解析或工具循环，不输出供应商密钥。
    diagnostic = [event[:1000] for event in events if not event.startswith("event: reasoning")]
    assert any(
        event.startswith("event: tool_call") and '"name": "get_current_time"' in event
        for event in events
    ), diagnostic
    assert any(
        event.startswith("event: token")
        and event.split("data:", 1)[1].strip() != '{"delta": ""}'
        for event in events
    )
    done = next(event for event in events if event.startswith("event: done"))
    assert '"status": "success"' in done
    async with AsyncSessionLocal() as db:
        from src.modules.conversation.model import Message

        assistant = list(
            (
                await db.scalars(
                    select(Message).where(
                        Message.conversation_id == context.conversation_id,
                        Message.role == "assistant",
                    )
                )
            ).all()
        )
        assert any(item.content for item in assistant)
        usage = sum(item.prompt_tokens + item.completion_tokens for item in assistant)
        print(f"Live Agent tool-call tokens: {usage}")
        assert usage <= 2000
