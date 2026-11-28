import asyncio
import hashlib
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, func

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.modules.model.model import LLMModel
from src.modules.provider.model import ModelProvider
from src.modules.provider.schema import ProviderCreate, ProviderUpdate
from src.modules.provider.service import ProviderService
import src.modules.permission.model
from src.modules.knowledge.model import KnowledgeBase, Document
from src.modules.knowledge.schema import KnowledgeBaseCreate
from src.modules.knowledge.service import KnowledgeService
from src.modules.knowledge.processing.pipeline import process_document
from src.modules.usage.model import LLMUsageLog


# 定价来源（查询日期：2026-11-28）：
# https://api-docs.deepseek.com/quick_start/pricing/
# https://api-docs.deepseek.com/updates/?release=releasing-the-full-suite-of-application-apis
# 官方公告指出 deepseek-chat/deepseek-reasoner 已于 2026-07-24 停用；当前定价页仅列
# deepseek-flash/deepseek-v4-pro，因此旧别名没有可确认的现行人民币单价，按约定填 0。
# 2026-11-28 的本机 live API 请求仍可调用这两个别名，故保留任务要求的模型 ID。
DEMO_MODELS = (
    {
        "model_id": "deepseek-chat",
        "name": "DeepSeek Chat",
        "capabilities": "function_call,streaming",
    },
    {
        "model_id": "deepseek-reasoner",
        "name": "DeepSeek Reasoner",
        "capabilities": "streaming,reasoning",
    },
)


async def seed_demo() -> tuple[int, int]:
    settings = get_settings()
    provider_created = 0
    model_created = 0
    async with AsyncSessionLocal() as session:
        async with session.begin():
            provider_service = ProviderService(session)
            provider = await session.scalar(select(ModelProvider).where(ModelProvider.name == "DeepSeek"))
            if provider is None:
                provider = await provider_service.create_provider(ProviderCreate(
                    name="DeepSeek",
                    type="deepseek",
                    endpoint=settings.DEEPSEEK_BASE_URL,
                    api_key=settings.DEEPSEEK_API_KEY or None,
                    description="DeepSeek OpenAI 兼容服务",
                ))
                provider_created = 1
                provider_id = provider.id
            else:
                provider_id = provider.id
                current_key = await provider_service.get_api_key(provider.id)
                update = ProviderUpdate(
                    type="deepseek",
                    endpoint=settings.DEEPSEEK_BASE_URL,
                    api_key=settings.DEEPSEEK_API_KEY if settings.DEEPSEEK_API_KEY and current_key != settings.DEEPSEEK_API_KEY else None,
                )
                await provider_service.update_provider(provider.id, update)

            for model_data in DEMO_MODELS:
                model = await session.scalar(select(LLMModel).where(LLMModel.model_id == model_data["model_id"]))
                if model is None:
                    model = LLMModel(
                        name=model_data["name"],
                        model_id=model_data["model_id"],
                        provider_id=provider_id,
                        capabilities=model_data["capabilities"],
                        context_length=1_000_000,
                        status="available",
                        input_price=Decimal("0"),
                        output_price=Decimal("0"),
                        currency="CNY",
                        is_default=model_data["model_id"] == "deepseek-chat",
                    )
                    session.add(model)
                    model_created += 1
                else:
                    model.provider_id = provider_id
                    model.name = model_data["name"]
                    model.capabilities = model_data["capabilities"]
                    model.context_length = 1_000_000
                    model.input_price = Decimal("0")
                    model.output_price = Decimal("0")
                    model.currency = "CNY"
                    model.is_default = model_data["model_id"] == "deepseek-chat"
    return provider_created, model_created


async def seed_knowledge_demo() -> tuple[str, int]:
    settings = get_settings()
    kb_name = "\u8fb0\u5149\u5e73\u53f0\u4f7f\u7528\u624b\u518c"
    source_path = Path(__file__).resolve().parents[1] / "docs" / "PROJECT_SPEC.md"
    content = source_path.read_bytes()
    content_hash = hashlib.sha256(content).hexdigest()
    async with AsyncSessionLocal() as session:
        kb = await session.scalar(select(KnowledgeBase).where(KnowledgeBase.name == kb_name))
        if kb is None:
            service = KnowledgeService(session)
            kb = await service.create_kb(KnowledgeBaseCreate(
                name=kb_name,
                description="\u8fb0\u5149 Agent \u5e73\u53f0\u9879\u76ee\u89c4\u683c\u4e0e\u4f7f\u7528\u624b\u518c",
                embedding_model=settings.EMBEDDING_MODEL,
                chunk_method="paragraph", chunk_size=500, chunk_overlap=50,
            ))
            await session.commit()
        existing = await session.scalar(select(Document).where(
            Document.knowledge_base_id == kb.id, Document.content_hash == content_hash,
        ))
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
                kb_id=kb_id, file_name=source_path.name, file_type="text/markdown",
                file_bytes=content, current_user="seed_demo", background_tasks=None,
            )
            await upload_session.commit()
            document_id = uploaded.id
    await process_document(document_id)
    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, document_id)
        token_count = await session.scalar(select(func.coalesce(func.sum(LLMUsageLog.total_tokens), 0)).where(
            LLMUsageLog.document_id == document_id, LLMUsageLog.source == "embedding_index",
        ))
    return (doc.status if doc else "missing"), int(token_count or 0)


async def main() -> None:
    providers, models = await seed_demo()
    print(f"新建供应商: {providers}，新建模型: {models}")
    status, tokens = await seed_knowledge_demo()
    print(f"演示知识库文档状态: {status}，向量化 token: {tokens}")


if __name__ == "__main__":
    asyncio.run(main())
