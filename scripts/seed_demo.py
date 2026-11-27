import asyncio
from decimal import Decimal

from sqlalchemy import select

from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.modules.model.model import LLMModel
from src.modules.provider.model import ModelProvider
from src.modules.provider.schema import ProviderCreate, ProviderUpdate
from src.modules.provider.service import ProviderService
import src.modules.permission.model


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


async def main() -> None:
    providers, models = await seed_demo()
    print(f"新建供应商: {providers}，新建模型: {models}")


if __name__ == "__main__":
    asyncio.run(main())
