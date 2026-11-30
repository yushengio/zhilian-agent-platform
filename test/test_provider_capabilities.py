from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from src.infra.database import AsyncSessionLocal
from src.modules.provider.model import ModelProvider
from src.modules.provider.schema import ProviderCreate
from src.utils.crypto_utils import encrypt
from test.test_security import add_user, token_for


@pytest.mark.parametrize("kind", ["anthropic", "azure", "arbitrary"])
def test_new_provider_rejects_unimplemented_protocols(kind):
    with pytest.raises(ValidationError):
        ProviderCreate(name="unsupported", type=kind, endpoint="https://example.test")


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("kind", ["anthropic", "azure", "old_custom_protocol"])
async def test_legacy_provider_metadata_read_delete_migrate_and_execution_block(
    client, monkeypatch, kind
):
    import httpx

    user = await add_user("provider-legacy", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        provider = ModelProvider(
            name="legacy",
            type=kind,
            endpoint="legacy:not-a-url",
            api_key=encrypt("synthetic-only"),
        )
        db.add(provider)
        await db.commit()
        pid = provider.id
    # 历史连接地址不应阻止不涉及连接的管理字段更新。
    result = (
        await client.put(
            f"/api/v1/providers/{pid}",
            headers=headers,
            json={
                "name": "legacy-renamed",
                "description": "管理信息",
                "type": kind,
                "endpoint": "legacy:not-a-url",
            },
        )
    ).json()
    assert result["code"] == 200, result
    assert result["data"]["type"] == kind
    assert "synthetic-only" not in str(result)
    assert (await client.get(f"/api/v1/providers/{pid}", headers=headers)).json()[
        "data"
    ]["type"] == kind
    network = AsyncMock(
        side_effect=AssertionError("unsupported provider must not send HTTP")
    )
    monkeypatch.setattr(httpx.AsyncClient, "get", network)
    # 仅对出站请求patch会同时影响测试客户端GET，因此测试动作使用POST。
    tested = (
        await client.post(f"/api/v1/providers/{pid}/test", headers=headers)
    ).json()["data"]
    assert tested["success"] is False and "暂不支持" in tested["message"]
    assert "调整" in tested["message"]
    network.assert_not_called()
    bad = (
        await client.put(
            f"/api/v1/providers/{pid}",
            headers=headers,
            json={"api_key": "new-synthetic"},
        )
    ).json()
    assert bad["code"] != 200
    migrated = (
        await client.put(
            f"/api/v1/providers/{pid}",
            headers=headers,
            json={"type": "custom", "endpoint": "https://example.test/v1"},
        )
    ).json()
    assert migrated["code"] == 200, migrated
    assert migrated["data"]["type"] == "custom"
    assert migrated["data"]["has_api_key"] is False
    removed = (await client.delete(f"/api/v1/providers/{pid}", headers=headers)).json()
    assert removed["code"] == 200


@pytest.mark.asyncio(loop_scope="session")
async def test_supported_provider_cannot_switch_to_unimplemented_type(client):
    user = await add_user("provider-supported", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    result = (
        await client.post(
            "/api/v1/providers",
            headers=headers,
            json={
                "name": "supported",
                "type": "custom",
                "endpoint": "https://example.test",
            },
        )
    ).json()
    pid = result["data"]["id"]
    result = (
        await client.put(
            f"/api/v1/providers/{pid}", headers=headers, json={"type": "anthropic"}
        )
    ).json()
    assert result["code"] != 200


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("kind", ["openai", "deepseek", "aliyun", "local", "custom"])
async def test_supported_types_can_create_test_connection_and_resolve_target(
    client, monkeypatch, kind
):
    import httpx
    from sqlalchemy import select

    from src.infra.llm_client import resolve_target
    from src.modules.model.model import LLMModel

    user = await add_user("provider-compatible", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    result = (
        await client.post(
            "/api/v1/providers",
            headers=headers,
            json={
                "name": "compatible",
                "type": kind,
                "endpoint": "https://example.test/v1",
                "api_key": "synthetic-only",
            },
        )
    ).json()
    assert result["code"] == 200, result
    pid = result["data"]["id"]

    async def models(client, url, **kwargs):
        assert url == "https://example.test/v1/models"
        assert client.follow_redirects is False
        return httpx.Response(200, json={"data": [{"id": "synthetic-model"}]})

    monkeypatch.setattr(httpx.AsyncClient, "get", models)
    tested = (
        await client.post(f"/api/v1/providers/{pid}/test", headers=headers)
    ).json()
    assert tested["data"]["success"] is True, tested
    async with AsyncSessionLocal() as db:
        model = LLMModel(
            name="synthetic",
            model_id="synthetic-model",
            provider_id=pid,
            status="available",
        )
        db.add(model)
        await db.commit()
        target = await resolve_target(db, model.id)
        assert target.provider_type == kind
        stored = await db.scalar(select(ModelProvider).where(ModelProvider.id == pid))
        assert stored.api_key != "synthetic-only"
