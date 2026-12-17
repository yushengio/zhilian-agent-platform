"""模型身份、每千报价契约与可回滚历史配置修复。"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.core.exceptions import BizException
from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import calculate_cost, resolve_target
from src.modules.agent.model import Agent
from src.modules.model.model import LLMModel
from src.modules.model.schema import ModelCreate, ModelUpdate
from src.modules.model.service import ModelService
from src.modules.provider.model import ModelProvider
from test.test_review_20261130 import resources

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_identity_edit_updates_target_and_preserves_agent_reference():
    _, aid, mid, _, _ = await resources()
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="new-provider", type="local", endpoint="http://127.0.0.1:19998/v1"
        )
        db.add(provider)
        await db.commit()
        result = await ModelService(db).update_model(
            mid, ModelUpdate(model_id="new-model", provider_id=provider.id)
        )
        await db.commit()
        assert (result.model_id, result.provider_id, result.provider_name) == (
            "new-model",
            provider.id,
            "new-provider",
        )
        target = await resolve_target(db, mid)
        assert (target.model_name, target.base_url, target.provider_id) == (
            "new-model",
            provider.endpoint,
            provider.id,
        )
        assert (await db.get(Agent, aid)).model_id == mid


@pytest.mark.parametrize(
    "invalid", [{"model_id": "review-model-b"}, {"provider_id": 987654321}]
)
async def test_invalid_identity_update_is_atomic(invalid):
    _, _, mid, _, _ = await resources()
    async with AsyncSessionLocal() as db:
        with pytest.raises(BizException):
            await ModelService(db).update_model(
                mid, ModelUpdate(name="must-not-stick", **invalid)
            )
        await db.commit()
        model = await db.get(LLMModel, mid)
        assert model.name == "review-model-a"
        assert model.model_id == "review-model-a"


@pytest.mark.parametrize(
    "payload",
    [
        {"currency": "M tokens"},
        {"currency": "K tokens"},
        {"currency": "ZZZ"},
        {"input_price": -1},
        {"output_price": "NaN"},
        {"input_price": "0.0000001"},
        {"model_id": " "},
        {"provider_id": 0},
    ],
)
async def test_model_update_rejects_invalid_identity_currency_and_price(payload):
    with pytest.raises(ValidationError):
        ModelUpdate(**payload)


async def test_model_prices_are_decimal_per_thousand_and_preserve_currency():
    data = ModelCreate(
        name="priced",
        model_id="priced",
        provider_id=1,
        currency="USD",
        input_price="0.002",
        output_price="0.004",
    )
    assert isinstance(data.input_price, Decimal)
    assert calculate_cost(1000, 0, data.input_price, data.output_price) == Decimal(
        "0.002000"
    )


async def test_history_plan_requires_currency_mapping_and_is_cas_reversible():
    from scripts.repair_model_config import apply_plan, build_plan

    _, _, mid, _, _ = await resources()
    async with AsyncSessionLocal() as db:
        model = await db.get(LLMModel, mid)
        model.currency = "M tokens"
        model.input_price = Decimal("2")
        model.output_price = Decimal("4")
        model.capabilities = "function_calling,streaming"
        await db.commit()
        unresolved = await build_plan(db)
        assert unresolved["unresolved"] == [
            {"id": mid, "reason": "旧报价缺少真实币种，请显式提供映射"}
        ]
        # 能力编码可确定地修复，但缺币种时不能猜测价格配置。
        entry = next(item for item in unresolved["changes"] if item["id"] == mid)
        assert entry["after"]["currency"] == "M tokens"
        plan = await build_plan(db, {str(mid): "CNY"})
        entry = next(item for item in plan["changes"] if item["id"] == mid)
        assert entry["after"]["input_price"] == "0.002000"
        assert entry["after"]["output_price"] == "0.004000"
        assert entry["after"]["capabilities"] == "function_call,streaming"
        assert "api_key" not in str(plan)
        await apply_plan(db, plan)
        await db.commit()
        assert await apply_plan(db, plan) == 0
        await apply_plan(db, plan, reverse=True)
        await db.commit()
        assert model.currency == "M tokens" and model.input_price == Decimal("2")
        await apply_plan(db, plan)
        await db.commit()
        model.input_price = Decimal("0.007")
        await db.commit()
        with pytest.raises(ValueError, match="已变化"):
            await apply_plan(db, plan, reverse=True)
        assert model.input_price == Decimal("0.007")
