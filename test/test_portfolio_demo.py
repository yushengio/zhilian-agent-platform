"""假模型作品集初始化必须不依赖外部 DNS 或携带供应商密钥。"""

import pytest
from sqlalchemy import select

from scripts.seed_demo import seed_demo
from src.core.config import get_settings
from src.infra.database import AsyncSessionLocal
from src.modules.api_key.model import ApiKey  # noqa: F401
from src.modules.provider.model import ModelProvider


@pytest.mark.asyncio(loop_scope="session")
async def test_fake_demo_seed_works_without_public_dns_and_ignores_provider_key(monkeypatch):
    from src.core import url_utils

    settings = get_settings()
    monkeypatch.setattr(settings, "LLM_FAKE_MODE", True)
    monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", "synthetic-key-must-not-be-seeded")

    async def reject_external_dns(host):
        raise ValueError("模拟离线环境无法解析目标主机")

    monkeypatch.setattr(url_utils, "_resolve_public_ips", reject_external_dns)
    assert await seed_demo() == (1, 2)
    assert await seed_demo() == (0, 0)
    async with AsyncSessionLocal() as db:
        provider = await db.scalar(select(ModelProvider))
        assert provider.type == "local"
        assert provider.endpoint == "http://127.0.0.1:8080/v1"
        assert not provider.api_key
