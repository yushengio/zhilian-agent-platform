import argparse
import asyncio
import hashlib
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.schema import AgentConfigSchema
from src.modules.alert.model import AlertRule
from src.modules.conversation.model import Conversation, Message
from src.modules.knowledge.model import Document, KnowledgeBase
from src.modules.knowledge.processing.pipeline import process_document
from src.modules.knowledge.schema import KnowledgeBaseCreate
from src.modules.knowledge.service import KnowledgeService
from src.modules.model.model import LLMModel
from src.modules.provider.model import ModelProvider
from src.modules.provider.schema import ProviderCreate, ProviderUpdate
from src.modules.provider.service import ProviderService
from src.modules.tool.builtins.registry import sync_builtins
from src.modules.tool.model import Tool
from src.modules.usage.model import LLMUsageLog
from src.modules.user.model import User
from src.utils.crypto_utils import encrypt

# 定价来源（查询日期：2026-11-29）：
# https://api-docs.deepseek.com/zh-cn/quick_start/pricing/
# 模型表单位为每 1K token，采用高峰、缓存未命中价，费用估算偏保守。
# 现有单价字段不区分缓存命中与高低峰；实际扣费以供应商账单为准。
# 能力标签沿用 function_call,streaming；审查时页面未列能力，当前页面已列 Tool Calls。
DEMO_MODELS = (
    {
        "model_id": "deepseek-flash",
        "name": "DeepSeek Flash",
        "input_price": Decimal("0.002"),
        "output_price": Decimal("0.008"),
        "capabilities": "function_call,streaming",
    },
    {
        "model_id": "deepseek-v4-pro",
        "name": "DeepSeek V4 Pro",
        "input_price": Decimal("0.009"),
        "output_price": Decimal("0.027"),
        "capabilities": "function_call,streaming",
    },
)


async def seed_demo() -> tuple[int, int]:
    settings = get_settings()
    # 假模型演示不依赖公网 DNS，也不把真实供应商密钥写入演示数据。
    provider_name = "本地假模型（演示）" if settings.LLM_FAKE_MODE else "DeepSeek"
    provider_type = "local" if settings.LLM_FAKE_MODE else "deepseek"
    endpoint = (
        "http://127.0.0.1:8080/v1"
        if settings.LLM_FAKE_MODE
        else settings.DEEPSEEK_BASE_URL
    )
    api_key = None if settings.LLM_FAKE_MODE else settings.DEEPSEEK_API_KEY or None
    provider_created = 0
    model_created = 0
    async with AsyncSessionLocal() as session:
        async with session.begin():
            provider_service = ProviderService(session)
            provider = await session.scalar(
                select(ModelProvider).where(ModelProvider.name == provider_name)
            )
            if provider is None:
                provider = await provider_service.create_provider(
                    ProviderCreate(
                        name=provider_name,
                        type=provider_type,
                        endpoint=endpoint,
                        api_key=api_key,
                        description="本地假模型，无外部请求" if settings.LLM_FAKE_MODE else "DeepSeek OpenAI 兼容服务",
                    )
                )
                provider_created = 1
                provider_id = provider.id
            else:
                provider_id = provider.id
                current_key = await provider_service.get_api_key(provider.id)
                update = ProviderUpdate(
                    type=provider_type,
                    endpoint=endpoint,
                    api_key=api_key if api_key and current_key != api_key else None,
                )
                await provider_service.update_provider(provider.id, update)

            for model_data in DEMO_MODELS:
                model = await session.scalar(
                    select(LLMModel).where(LLMModel.model_id == model_data["model_id"])
                )
                if model is None:
                    model = LLMModel(
                        name=model_data["name"],
                        model_id=model_data["model_id"],
                        provider_id=provider_id,
                        capabilities=model_data["capabilities"],
                        context_length=1_000_000,
                        status="available",
                        input_price=model_data["input_price"],
                        output_price=model_data["output_price"],
                        currency="CNY",
                        is_default=model_data["model_id"] == "deepseek-flash",
                    )
                    session.add(model)
                    model_created += 1
                else:
                    model.provider_id = provider_id
                    model.name = model_data["name"]
                    model.capabilities = model_data["capabilities"]
                    model.context_length = 1_000_000
                    model.input_price = model_data["input_price"]
                    model.output_price = model_data["output_price"]
                    model.currency = "CNY"
                    model.is_default = model_data["model_id"] == "deepseek-flash"
    return provider_created, model_created


async def seed_knowledge_demo() -> tuple[str, int]:
    settings = get_settings()
    kb_name = "\u8fb0\u5149\u5e73\u53f0\u4f7f\u7528\u624b\u518c"
    source_path = Path(__file__).resolve().parents[1] / "docs" / "PROJECT_SPEC.md"
    content = source_path.read_bytes()
    content_hash = hashlib.sha256(content).hexdigest()
    async with AsyncSessionLocal() as session:
        kb = await session.scalar(
            select(KnowledgeBase).where(KnowledgeBase.name == kb_name)
        )
        if kb is None:
            service = KnowledgeService(session)
            kb = await service.create_kb(
                KnowledgeBaseCreate(
                    name=kb_name,
                    description="\u8fb0\u5149 Agent \u5e73\u53f0\u9879\u76ee\u89c4\u683c\u4e0e\u4f7f\u7528\u624b\u518c",
                    embedding_model=settings.EMBEDDING_MODEL,
                    chunk_method="paragraph",
                    chunk_size=500,
                    chunk_overlap=50,
                )
            )
            await session.commit()
        existing = await session.scalar(
            select(Document).where(
                Document.knowledge_base_id == kb.id,
                Document.content_hash == content_hash,
            )
        )
        if existing is not None:
            document_id = existing.id
            already_complete = existing.status == "completed"
        else:
            document_id = None
            already_complete = False
        kb_id = kb.id
    if already_complete:
        return "completed", 0
    if document_id is None:
        async with AsyncSessionLocal() as upload_session:
            upload_service = KnowledgeService(upload_session)
            uploaded = await upload_service.upload_document(
                kb_id=kb_id,
                file_name=source_path.name,
                content_type="text/markdown",
                file_bytes=content,
                current_user="seed_demo",
                background_tasks=None,
            )
            await upload_session.commit()
            document_id = uploaded.id
    await process_document(document_id)
    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, document_id)
        token_count = await session.scalar(
            select(func.coalesce(func.sum(LLMUsageLog.total_tokens), 0)).where(
                LLMUsageLog.document_id == document_id,
                LLMUsageLog.source == "embedding_index",
            )
        )
    return (doc.status if doc else "missing"), int(token_count or 0)


async def seed_agent_demo() -> tuple[int, int]:
    """创建 Agent 运行时演示数据。返回 (agent_created, http_tool_created)。"""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await sync_builtins(session)
            model = await session.scalar(
                select(LLMModel).where(LLMModel.model_id == "deepseek-flash")
            )
            knowledge_base = await session.scalar(
                select(KnowledgeBase).where(
                    KnowledgeBase.name
                    == "\u8fb0\u5149\u5e73\u53f0\u4f7f\u7528\u624b\u518c"
                )
            )
            if model is None or knowledge_base is None:
                return 0, 0
            builtins = list(
                (
                    await session.scalars(
                        select(Tool).where(
                            Tool.name.in_(["get_current_time", "calculator"])
                        )
                    )
                ).all()
            )
            http_tool = await session.scalar(
                select(Tool).where(Tool.name == "github_zen")
            )
            http_created = 0
            if http_tool is None:
                http_tool = Tool(
                    name="github_zen",
                    description="从 GitHub 获取一条随机的 Zen 句子。",
                    type="http_api",
                    status="disabled",
                    config={
                        "method": "GET",
                        "url": "https://api.github.com/zen",
                        "timeout": 10000,
                        "max_response_chars": 4000,
                        "headers": {
                            "Accept": encrypt("text/plain"),
                            "X-GitHub-Api-Version": encrypt("2026-03-10"),
                            "User-Agent": encrypt("Chenguang-Agent-Platform-Demo"),
                        },
                    },
                    function_definition={
                        "name": "github_zen",
                        "description": "获取一条 GitHub Zen 句子。",
                        "parameters": {
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                    },
                )
                session.add(http_tool)
                http_created = 1
            else:
                http_tool.status = "disabled"
            agent = await session.scalar(
                select(Agent).where(Agent.name == "\u5e73\u53f0\u52a9\u624b")
            )
            config = AgentConfigSchema(
                system_prompt="你是辰光 Agent 平台助手。优先依据知识库资料回答，缺少依据时明确说明。",
                rag_enabled=True,
                knowledge_base_ids=[knowledge_base.id],
                retrieval_strategy="hybrid",
                top_k=5,
                similarity_threshold=0.4,
                tools_enabled=True,
                tool_ids=[tool.id for tool in builtins] + [http_tool.id],
                welcome_message="你好，我可以帮你了解辰光 Agent 平台。",
                suggested_questions=[
                    "这个平台的知识库支持哪些文件格式？",
                    "今天星期几？",
                    "计算（12 + 8）乘以 3。",
                ],
            ).model_dump()
            agent_created = 0
            if agent is None:
                agent = Agent(
                    name="\u5e73\u53f0\u52a9\u624b",
                    description="辰光 Agent 平台知识库与工具演示。",
                    type="conversation",
                    status="inactive",
                    model_id=model.id,
                    config=config,
                    version="v0.1",
                    created_by="seed_demo",
                )
                session.add(agent)
                await session.flush()
                agent_created = 1
            else:
                agent.model_id = model.id
                agent.config = config
            current_version = await session.scalar(
                select(AgentVersion).where(
                    AgentVersion.agent_id == agent.id, AgentVersion.is_current.is_(True)
                )
            )
            if current_version is None:
                version = "v0.2" if agent.version == "v0.1" else agent.version
                session.add(
                    AgentVersion(
                        agent_id=agent.id,
                        version=version,
                        config=config,
                        changelog="任务 05 运行时演示配置",
                        is_current=True,
                        published_by="seed_demo",
                    )
                )
                agent.version = version
                agent.status = "inactive"
    return agent_created, http_created


async def seed_alert_rules() -> int:
    settings = get_settings()
    examples = [
        {
            "name": "模型调用失败率偏高",
            "metric": "error_rate",
            "operator": "gt",
            "threshold": 20,
            "window_minutes": 30,
            "min_samples": 10,
            "severity": "warning",
            "cooldown_minutes": 60,
        },
        {
            "name": "当日费用超过月预算十分之一",
            "metric": "cost_daily",
            "operator": "gt",
            "threshold": settings.MONTHLY_BUDGET_CNY * 0.1,
            "window_minutes": 1440,
            "min_samples": 1,
            "severity": "warning",
            "cooldown_minutes": 120,
        },
    ]
    created = 0
    async with AsyncSessionLocal() as session:
        for item in examples:
            existing = await session.scalar(
                select(AlertRule).where(AlertRule.name == item["name"])
            )
            if existing is None:
                session.add(AlertRule(**item))
                created += 1
        await session.commit()
    return created


async def seed_history(clear: bool = False) -> int:
    if clear:
        async with AsyncSessionLocal() as session:
            ids = list(
                (
                    await session.scalars(
                        select(Conversation.id).where(
                            Conversation.title.like("[演示]%")
                        )
                    )
                ).all()
            )
            if ids:
                await session.execute(
                    delete(LLMUsageLog).where(LLMUsageLog.conversation_id.in_(ids))
                )
                await session.execute(
                    delete(Conversation).where(Conversation.id.in_(ids))
                )
            await session.commit()
        from src.modules.analytics.service import rebuild_daily_stats

        today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
        await rebuild_daily_stats(today - timedelta(days=30), today)
        return len(ids)
    await seed_agent_demo()
    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).order_by(User.id))
        agent = await session.scalar(select(Agent).where(Agent.name == "平台助手"))
        if user is None or agent is None:
            return 0
        existing = (
            await session.scalar(
                select(func.count(Conversation.id)).where(
                    Conversation.title.like("[演示]%")
                )
            )
            or 0
        )
        if existing:
            from src.modules.analytics.service import rebuild_daily_stats

            today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
            await rebuild_daily_stats(today - timedelta(days=30), today)
            return 0
        rng = random.Random(20261128)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        topics = [
            "知识库文件格式",
            "账号权限",
            "如何创建 Agent",
            "模型调用失败",
            "如何上传文档",
            "API 接口配置",
        ]
        for i in range(300):
            created = now - timedelta(
                days=rng.randrange(30),
                hours=rng.randrange(24),
                minutes=rng.randrange(60),
            )
            question = rng.choice(topics)
            status = "error" if i % 29 == 0 else "completed"
            total_cost = Decimal(rng.randrange(0, 1000)) / Decimal(100000)
            conversation = Conversation(
                agent_id=agent.id,
                agent_name=agent.name,
                agent_version=agent.version,
                user_id=user.id,
                source="debug",
                title=f"[演示] {question} #{i + 1}",
                status=status,
                message_count=2,
                total_tokens=rng.randrange(200, 1800),
                total_cost=total_cost,
                last_message_at=created + timedelta(seconds=4),
                satisfaction=(
                    "positive" if i % 5 == 0 else "negative" if i % 17 == 0 else None
                ),
                tags=["已解决"] if i % 4 == 0 else ["需要跟进"] if i % 17 == 0 else [],
            )
            session.add(conversation)
            await session.flush()
            latency = rng.randrange(200, 1800)
            session.add_all(
                [
                    Message(
                        conversation_id=conversation.id,
                        role="user",
                        content=question,
                        status="success",
                        created_at=created,
                    ),
                    Message(
                        conversation_id=conversation.id,
                        role="assistant",
                        content=f"关于{question}的演示答复。",
                        status="error" if status == "error" else "success",
                        prompt_tokens=400,
                        completion_tokens=100,
                        latency_ms=latency,
                        cost=total_cost,
                        feedback="dislike"
                        if i % 17 == 0
                        else "like"
                        if i % 5 == 0
                        else None,
                        feedback_comment="需要更具体的说明" if i % 17 == 0 else None,
                        created_at=created + timedelta(seconds=4),
                    ),
                ]
            )
            session.add(
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    user_id=user.id,
                    model_id=agent.model_id,
                    model_name="DeepSeek Chat",
                    agent_id=agent.id,
                    conversation_id=conversation.id,
                    prompt_tokens=400,
                    completion_tokens=100,
                    total_tokens=500,
                    cost=total_cost,
                    latency_ms=latency,
                    status="error" if status == "error" else "success",
                    created_at=created + timedelta(seconds=4),
                )
            )
        await session.commit()
    from src.modules.analytics.service import rebuild_daily_stats

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    await rebuild_daily_stats(today - timedelta(days=30), today)
    return 300


async def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--with-history", action="store_true")
    group.add_argument("--clear-history", action="store_true")
    args = parser.parse_args()
    if args.clear_history:
        count = await seed_history(clear=True)
        print(f"删除演示历史会话: {count}")
        return
    providers, models = await seed_demo()
    print(f"新建供应商: {providers}，新建模型: {models}")
    status, tokens = await seed_knowledge_demo()
    print(f"演示知识库文档状态: {status}，向量化 token: {tokens}")
    agents, http_tools = await seed_agent_demo()
    print(f"新建演示 Agent: {agents}，新建 HTTP 演示工具: {http_tools}")
    if args.with_history:
        count = await seed_history()
        print(f"生成演示历史会话: {count}")
    rules = await seed_alert_rules()
    print(f"新建告警示例规则: {rules}")


if __name__ == "__main__":
    asyncio.run(main())
