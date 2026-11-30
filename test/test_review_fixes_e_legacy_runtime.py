"""未确认历史报价时不能继续以错误单位生成账单。"""

import pytest

from src.core.exceptions import BizException
from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import resolve_target
from src.modules.model.model import LLMModel
from test.test_review_20261130 import resources


@pytest.mark.asyncio(loop_scope="session")
async def test_unconfirmed_legacy_price_cannot_start_model_call():
    _, _, mid, *_ = await resources()
    async with AsyncSessionLocal() as db:
        model = await db.get(LLMModel, mid)
        model.currency = "M tokens"
        await db.commit()
        with pytest.raises(BizException) as error:
            await resolve_target(db, mid)
        assert "币种" in error.value.message and error.value.code == 41006
