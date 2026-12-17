import pytest

from scripts.migrate_agent_config import migrate_config
from src.modules.agent.schema import AgentConfigSchema


def test_agent_config_uses_flat_frontend_contract_and_defaults():
    config = AgentConfigSchema.model_validate(
        {
            "system_prompt": "hello",
            "temperature": 1.2,
            "knowledge_base_ids": [3, 5],
            "tool_ids": [9],
            "suggested_questions": ["one"],
        }
    )
    assert config.model_dump() == {
        "system_prompt": "hello",
        "prompt_id": None,
        "variables": [],
        "temperature": 1.2,
        "max_tokens": 4096,
        "top_p": 1.0,
        "rag_enabled": False,
        "knowledge_base_ids": [3, 5],
        "retrieval_strategy": "hybrid",
        "top_k": 5,
        "similarity_threshold": 0.5,
        "tools_enabled": False,
        "tool_ids": [9],
        "welcome_message": "",
        "suggested_questions": ["one"],
        "max_turns": 20,
        "timeout": 60,
    }


def test_agent_config_rejects_unknown_fields():
    with pytest.raises(ValueError):
        AgentConfigSchema.model_validate({"temperature": 0.5, "typo": True})


def test_nested_agent_config_migration_is_idempotent():
    old = {
        "model": {"temperature": 1.1, "maxTokens": 2000, "topP": 0.8},
        "prompt": {"systemPrompt": "legacy", "promptTemplateId": 4},
        "rag": {"enabled": True, "knowledgeBaseIds": [1], "topK": 8},
        "tools": {"enabled": True, "toolIds": [2]},
        "advanced": {"welcomeMessage": "hi", "maxTurns": 30, "timeout": 90},
    }
    migrated = migrate_config(old)
    assert migrated["system_prompt"] == "legacy"
    assert migrated["knowledge_base_ids"] == [1]
    assert migrated["tool_ids"] == [2]
    assert migrate_config(migrated) == migrated


def test_rollback_request_requires_exactly_one_selector():
    from src.modules.agent.schema import RollbackRequest
    from src.modules.prompt.schema import RollbackRequest as PromptRollbackRequest

    assert RollbackRequest(version="v0.2").version == "v0.2"
    assert PromptRollbackRequest(version_id=3).version_id == 3
    for request_schema in (RollbackRequest, PromptRollbackRequest):
        with pytest.raises(ValueError):
            request_schema()
        with pytest.raises(ValueError):
            request_schema(version_id=3, version="v0.2")


def test_provider_key_encryption_round_trip():
    from src.utils.crypto_utils import decrypt, encrypt

    encrypted = encrypt("provider-secret")
    assert encrypted != "provider-secret"
    assert decrypt(encrypted) == "provider-secret"


async def contract_admin_headers():
    from src.infra.database import AsyncSessionLocal
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt
    from src.utils.password_utils import hash_password

    async with AsyncSessionLocal() as session:
        user = User(
            username="contract-admin",
            email="contract-admin@example.com",
            hashed_password=hash_password("test-password"),
            is_superuser=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        token = encode_jwt({"sub": str(user.id), "username": user.username})
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_flat_config_round_trip_and_reference_validation(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent

    headers = await contract_admin_headers()
    config = {
        "system_prompt": "act as helper",
        "prompt_id": None,
        "variables": [],
        "temperature": 1.1,
        "max_tokens": 2048,
        "top_p": 0.9,
        "rag_enabled": True,
        "knowledge_base_ids": [],
        "retrieval_strategy": "hybrid",
        "top_k": 8,
        "similarity_threshold": 0.45,
        "tools_enabled": True,
        "tool_ids": [],
        "welcome_message": "welcome",
        "suggested_questions": ["q1"],
        "max_turns": 24,
        "timeout": 90,
    }
    created = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "contract-agent", "type": "conversational", "config": config},
    )
    assert created.status_code == 200
    agent_id = created.json()["data"]["id"]
    assert created.json()["data"]["config"] == config
    read = await client.get(f"/api/v1/agents/{agent_id}", headers=headers)
    assert read.json()["data"]["config"] == config

    async with AsyncSessionLocal() as session:
        legacy = Agent(
            name="legacy-config",
            type="conversational",
            config={"system_prompt": "legacy"},
        )
        session.add(legacy)
        await session.commit()
        legacy_id = legacy.id
    legacy_read = await client.get(f"/api/v1/agents/{legacy_id}", headers=headers)
    assert legacy_read.json()["data"]["config"]["system_prompt"] == "legacy"
    assert legacy_read.json()["data"]["config"]["timeout"] == 60

    invalid = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": "bad",
            "type": "conversational",
            "config": {**config, "unknown": True},
        },
    )
    assert invalid.status_code == 422
    missing_reference = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": "bad-ref",
            "type": "conversational",
            "config": {**config, "knowledge_base_ids": [999999]},
        },
    )
    assert missing_reference.status_code == 200
    assert missing_reference.json()["code"] == 45005
    for field, value in (("tool_ids", [999999]), ("prompt_id", 999999)):
        invalid_reference = await client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "bad-ref",
                "type": "conversational",
                "config": {**config, field: value},
            },
        )
        assert invalid_reference.json()["code"] == 45005
    invalid_model = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": "bad-model",
            "type": "conversational",
            "model_id": 999999,
            "config": config,
        },
    )
    assert invalid_model.json()["code"] == 45005


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_and_prompt_rollback_accept_both_contracts(client):
    headers = await contract_admin_headers()
    created = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": "rollback-agent",
            "type": "conversational",
            "config": {"system_prompt": "first"},
        },
    )
    agent_id = created.json()["data"]["id"]
    await client.post(
        f"/api/v1/agents/{agent_id}/publish",
        headers=headers,
        json={"changelog": "first"},
    )
    versions = (
        await client.get(f"/api/v1/agents/{agent_id}/versions", headers=headers)
    ).json()["data"]
    await client.put(
        f"/api/v1/agents/{agent_id}",
        headers=headers,
        json={"config": {"system_prompt": "second"}},
    )
    await client.post(
        f"/api/v1/agents/{agent_id}/publish",
        headers=headers,
        json={"changelog": "second"},
    )
    by_version = await client.post(
        f"/api/v1/agents/{agent_id}/rollback",
        headers=headers,
        json={"version": versions[-1]["version"]},
    )
    assert (
        by_version.status_code == 200
        and by_version.json()["data"]["config"]["system_prompt"] == "first"
    )
    by_id = await client.post(
        f"/api/v1/agents/{agent_id}/rollback",
        headers=headers,
        json={"version_id": versions[-1]["id"]},
    )
    assert by_id.status_code == 200
    for body in ({}, {"version": "v0.1", "version_id": versions[-1]["id"]}):
        assert (
            await client.post(
                f"/api/v1/agents/{agent_id}/rollback", headers=headers, json=body
            )
        ).status_code == 422
    other_agent = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "other-agent", "type": "conversational"},
    )
    other_id = other_agent.json()["data"]["id"]
    await client.post(f"/api/v1/agents/{other_id}/publish", headers=headers, json={})
    foreign_agent_version = (
        await client.get(f"/api/v1/agents/{other_id}/versions", headers=headers)
    ).json()["data"][0]
    foreign_rollback = await client.post(
        f"/api/v1/agents/{agent_id}/rollback",
        headers=headers,
        json={"version_id": foreign_agent_version["id"]},
    )
    assert foreign_rollback.json()["code"] == 45004

    prompt = await client.post(
        "/api/v1/prompts",
        headers=headers,
        json={"name": "contract-prompt", "content": "first"},
    )
    prompt_id = prompt.json()["data"]["id"]
    await client.post(f"/api/v1/prompts/{prompt_id}/publish", headers=headers, json={})
    prompt_versions = (
        await client.get(f"/api/v1/prompts/{prompt_id}/versions", headers=headers)
    ).json()["data"]
    await client.put(
        f"/api/v1/prompts/{prompt_id}", headers=headers, json={"content": "second"}
    )
    await client.post(f"/api/v1/prompts/{prompt_id}/publish", headers=headers, json={})
    reverted = await client.post(
        f"/api/v1/prompts/{prompt_id}/rollback",
        headers=headers,
        json={"version": prompt_versions[-1]["version"]},
    )
    assert reverted.status_code == 200 and reverted.json()["data"]["content"] == "first"
    reverted_by_id = await client.post(
        f"/api/v1/prompts/{prompt_id}/rollback",
        headers=headers,
        json={"version_id": prompt_versions[-1]["id"]},
    )
    assert reverted_by_id.status_code == 200
    for body in ({}, {"version": "v0.2", "version_id": prompt_versions[-1]["id"]}):
        assert (
            await client.post(
                f"/api/v1/prompts/{prompt_id}/rollback", headers=headers, json=body
            )
        ).status_code == 422
    other_prompt = await client.post(
        "/api/v1/prompts",
        headers=headers,
        json={"name": "other-prompt", "content": "other"},
    )
    other_prompt_id = other_prompt.json()["data"]["id"]
    await client.post(
        f"/api/v1/prompts/{other_prompt_id}/publish", headers=headers, json={}
    )
    foreign_prompt_version = (
        await client.get(f"/api/v1/prompts/{other_prompt_id}/versions", headers=headers)
    ).json()["data"][0]
    foreign_prompt_rollback = await client.post(
        f"/api/v1/prompts/{prompt_id}/rollback",
        headers=headers,
        json={"version_id": foreign_prompt_version["id"]},
    )
    assert foreign_prompt_rollback.json()["code"] == 42002


@pytest.mark.asyncio(loop_scope="session")
async def test_lists_use_page_result_and_all_flag(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.permission.model import Permission
    from src.modules.role.model import Role
    from src.modules.user.model import User
    from src.utils.password_utils import hash_password

    headers = await contract_admin_headers()
    async with AsyncSessionLocal() as session:
        session.add_all(
            [Role(code="page-role-a", name="A"), Role(code="page-role-b", name="B")]
        )
        session.add_all(
            [
                Permission(code="page:read-a", name="A"),
                Permission(code="page:read-b", name="B"),
            ]
        )
        session.add_all(
            [
                User(
                    username="page-user-a",
                    email="page-a@example.com",
                    hashed_password=hash_password("test-password"),
                ),
                User(
                    username="page-user-b",
                    email="page-b@example.com",
                    hashed_password=hash_password("test-password"),
                ),
            ]
        )
        await session.commit()
    for path in ("users", "roles", "permissions"):
        response = await client.get(
            f"/api/v1/{path}?page=1&page_size=1", headers=headers
        )
        assert response.json()["data"]["page_size"] == 1
        assert "items" in response.json()["data"] and "total" in response.json()["data"]
    for path in ("roles", "permissions"):
        response = await client.get(f"/api/v1/{path}?all=true", headers=headers)
        assert response.json()["data"]["page"] == 1
        assert response.json()["data"]["page_size"] == response.json()["data"]["total"]


@pytest.mark.asyncio(loop_scope="session")
async def test_provider_key_is_encrypted_and_model_filter_is_paginated(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.provider.service import ProviderService

    headers = await contract_admin_headers()
    secret = "provider-api-key-test"
    created = await client.post(
        "/api/v1/providers",
        headers=headers,
        json={
            "name": "contract-provider",
            "type": "custom",
            "endpoint": "https://example.test",
            "api_key": secret,
        },
    )
    provider_id = created.json()["data"]["id"]
    assert created.json()["data"]["has_api_key"] is True
    assert secret not in created.text and "api_key" not in created.json()["data"]
    providers = await client.get(
        "/api/v1/providers?page=1&page_size=100", headers=headers
    )
    assert secret not in providers.text
    assert all(
        "api_key" not in provider for provider in providers.json()["data"]["items"]
    )
    async with AsyncSessionLocal() as session:
        provider = await session.get(ModelProvider, provider_id)
        encrypted_value = provider.api_key
        assert encrypted_value != secret
        assert await ProviderService(session).get_api_key(provider_id) == secret
        session.add_all(
            [
                LLMModel(
                    name="Page model 1",
                    model_id="page-model-1",
                    provider_id=provider_id,
                ),
                LLMModel(
                    name="Page model 2",
                    model_id="page-model-2",
                    provider_id=provider_id,
                ),
            ]
        )
        await session.commit()
    listing = await client.get(f"/api/v1/providers/{provider_id}", headers=headers)
    assert listing.json()["data"]["model_count"] == 2
    assert secret not in listing.text
    models = await client.get(
        f"/api/v1/models?provider_id={provider_id}&page=1&page_size=1", headers=headers
    )
    assert models.json()["data"]["total"] == 2
    assert len(models.json()["data"]["items"]) == 1
    await client.put(
        f"/api/v1/providers/{provider_id}",
        headers=headers,
        json={"name": "renamed-provider"},
    )
    unchanged = await client.put(
        f"/api/v1/providers/{provider_id}", headers=headers, json={"api_key": None}
    )
    assert unchanged.json()["data"]["has_api_key"] is True
    async with AsyncSessionLocal() as session:
        assert (
            await session.get(ModelProvider, provider_id)
        ).api_key == encrypted_value
    cleared = await client.put(
        f"/api/v1/providers/{provider_id}", headers=headers, json={"api_key": ""}
    )
    assert cleared.json()["data"]["has_api_key"] is False
    async with AsyncSessionLocal() as session:
        assert (await session.get(ModelProvider, provider_id)).api_key is None


@pytest.mark.asyncio(loop_scope="session")
async def test_datetime_responses_include_utc_suffix(client):
    headers = await contract_admin_headers()
    response = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "utc-agent", "type": "conversational"},
    )
    assert response.json()["data"]["created_at"].endswith("Z")
    assert response.json()["data"]["config"]["timeout"] == 60


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_knowledge_base_schedules_minio_cleanup(client, monkeypatch):
    from unittest.mock import Mock

    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document, KnowledgeBase

    headers = await contract_admin_headers()
    async with AsyncSessionLocal() as session:
        knowledge_base = KnowledgeBase(name="delete-test-kb", embedding_model="test")
        session.add(knowledge_base)
        await session.flush()
        document = Document(
            knowledge_base_id=knowledge_base.id,
            file_name="test.txt",
            file_type="txt",
            minio_path="kb/test/object.txt",
            status="pending",
        )
        session.add(document)
        await session.commit()
        knowledge_base_id = knowledge_base.id
    delete_mock = Mock()
    monkeypatch.setattr("src.modules.knowledge.service.delete_object", delete_mock)

    async def drop_collection(_kb_id):
        return None

    monkeypatch.setattr(
        "src.modules.knowledge.service.KnowledgeService._drop_milvus_collection",
        staticmethod(drop_collection),
    )
    response = await client.delete(
        f"/api/v1/knowledge-bases/{knowledge_base_id}", headers=headers
    )
    assert response.status_code == 200
    delete_mock.assert_called_once_with("kb/test/object.txt")


@pytest.mark.asyncio(loop_scope="session")
async def test_agent_config_migration_script_updates_rows_once():
    from scripts.migrate_agent_config import migrate_agent_configs
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent, AgentVersion

    async with AsyncSessionLocal() as session:
        agent = Agent(
            name="migration-agent",
            type="conversational",
            config={"rag": {"enabled": True, "knowledgeBaseIds": [1]}},
        )
        session.add(agent)
        await session.flush()
        session.add(
            AgentVersion(
                agent_id=agent.id, version="v0.2", config={"advanced": {"maxTurns": 40}}
            )
        )
        await session.commit()
        agent_id = agent.id
    assert await migrate_agent_configs() == (1, 1)
    assert await migrate_agent_configs() == (0, 0)
    async with AsyncSessionLocal() as session:
        agent = await session.get(Agent, agent_id)
        assert agent.config["rag_enabled"] is True
        assert agent.config["knowledge_base_ids"] == [1]


@pytest.mark.asyncio(loop_scope="session")
async def test_provider_key_migration_is_idempotent():
    from scripts.encrypt_provider_keys import encrypt_provider_keys
    from src.infra.database import AsyncSessionLocal
    from src.modules.provider.model import ModelProvider
    from src.utils.crypto_utils import decrypt

    async with AsyncSessionLocal() as session:
        provider = ModelProvider(
            name="migration-provider",
            type="custom",
            endpoint="https://example.test",
            api_key="plain-key",
        )
        session.add(provider)
        await session.commit()
        provider_id = provider.id
    assert await encrypt_provider_keys() == 1
    assert await encrypt_provider_keys() == 0
    async with AsyncSessionLocal() as session:
        provider = await session.get(ModelProvider, provider_id)
        assert decrypt(provider.api_key) == "plain-key"
