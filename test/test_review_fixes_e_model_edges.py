"""模型页面规范请求到 SDK 与账单的闭环，以及迁移计划拒绝边界。"""

import copy
import json
from decimal import Decimal

import httpx2
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from src.core.config import get_settings
from src.infra import llm_client
from src.infra.database import AsyncSessionLocal
from src.modules.model.model import LLMModel
from src.modules.model.schema import ModelUpdate
from src.modules.provider.model import ModelProvider
from src.modules.usage.model import LLMUsageLog
from test.test_llm_clients import install_openai_mock
from test.test_review_20261130 import resources
from test.test_security import token_for

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_page_canonical_payload_reaches_sdk_identity_and_exact_currency_bill(
    client, monkeypatch
):
    user, _, mid, _, _ = await resources()
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="updated-target", type="local", endpoint="http://127.0.0.1:19998/v1"
        )
        db.add(provider)
        await db.commit()
        pid = provider.id
    # 与浏览器 R10 百万报价 2/4 换算后发出的每千 payload 保持一致。
    response = await client.put(
        f"/api/v1/models/{mid}",
        headers={"Authorization": "Bearer " + token_for(user)},
        json={
            "model_id": "updated-sdk-model",
            "provider_id": pid,
            "currency": "USD",
            "input_price": 0.002,
            "output_price": 0.004,
            "capabilities": ["function_call"],
        },
    )
    assert response.json()["code"] == 200
    seen = []
    definitions = [
        {
            "type": "function",
            "function": {
                "name": "configured_tool",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]

    def handler(request):
        body = json.loads(request.content)
        seen.append((request.url.host, request.url.port, request.url.path, body))
        return httpx2.Response(
            200,
            json={
                "id": "synthetic-priced",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "done"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 500,
                    "total_tokens": 1500,
                },
            },
        )

    install_openai_mock(monkeypatch, llm_client, handler)
    monkeypatch.setattr(get_settings(), "LLM_FAKE_MODE", False)
    async with AsyncSessionLocal() as db:
        target = await llm_client.resolve_target(db, mid)
    result = await llm_client.chat(
        target,
        [{"role": "user", "content": "synthetic"}],
        tools=definitions,
        source="model_test",
    )
    assert result.content == "done"
    assert len(seen) == 1 and seen[0][:3] == (
        "127.0.0.1",
        19998,
        "/v1/chat/completions",
    )
    assert seen[0][3]["model"] == "updated-sdk-model"
    assert seen[0][3]["tools"] == definitions
    async with AsyncSessionLocal() as db:
        log = await db.scalar(select(LLMUsageLog).where(LLMUsageLog.model_id == mid))
        assert (log.provider_id, log.model_name, log.currency, log.total_tokens) == (
            pid,
            "updated-sdk-model",
            "USD",
            1500,
        )
        assert log.cost == Decimal("0.004000")


async def test_history_plan_rejects_cross_database_and_tampered_prices_before_writing():
    from scripts.repair_model_config import apply_plan, build_plan

    _, _, mid, _, _ = await resources()
    async with AsyncSessionLocal() as db:
        model = await db.get(LLMModel, mid)
        model.currency = "M tokens"
        model.input_price = Decimal("2")
        await db.commit()
        plan = await build_plan(db, {str(mid): "USD"})
        wrong_db = {**plan, "database": "chenguang"}
        with pytest.raises(ValueError, match="数据库"):
            await apply_plan(db, wrong_db)
        tampered = copy.deepcopy(plan)
        tampered["changes"][0]["after"]["input_price"] = "0.003000"
        with pytest.raises(ValueError, match="规则"):
            await apply_plan(db, tampered)
        await db.commit()
        await db.refresh(model)
        assert model.currency == "M tokens" and model.input_price == Decimal("2")


async def test_price_schema_matches_numeric_storage_boundary_without_rounding():
    assert ModelUpdate(input_price="9999.999999").input_price == Decimal("9999.999999")
    for value in ("10000", "0.0000001", "Infinity", "-0.000001"):
        with pytest.raises(ValidationError):
            ModelUpdate(input_price=value)
