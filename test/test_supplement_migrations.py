import pytest
from cryptography.fernet import Fernet

from scripts.encrypt_provider_keys import encrypt_provider_keys
from scripts.migrate_agent_config import migrate_agent_configs, migrate_config
from src.infra.database import AsyncSessionLocal
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.schema import AgentConfigSchema
from src.modules.api_key import model as _api_key_model  # noqa: F401
from src.modules.provider.model import ModelProvider
from src.modules.provider.service import ProviderService
from src.utils.crypto_utils import decrypt, encrypt

MIXED_CONFIG = {
    "model": {"temperature": 0.9, "maxTokens": 1024},
    "prompt": {"systemPrompt": "旧提示词", "promptTemplateId": 9},
    "rag": {"enabled": True, "knowledgeBaseIds": [1]},
    "tools": {"enabled": True, "toolIds": [2]},
    "advanced": {"welcomeMessage": "旧欢迎语", "suggestedQuestions": ["旧问题"]},
    "system_prompt": "保留扁平提示词",
    "prompt_id": None,
    "temperature": 0,
    "rag_enabled": False,
    "knowledge_base_ids": [],
    "tools_enabled": False,
    "tool_ids": [],
    "welcome_message": "",
    "suggested_questions": [],
    "timeout": 120,
}


def test_mixed_agent_config_preserves_explicit_flat_values():
    migrated = migrate_config(MIXED_CONFIG)
    for field in AgentConfigSchema.model_fields:
        if field in MIXED_CONFIG:
            assert migrated[field] == MIXED_CONFIG[field], field
    assert migrated["max_tokens"] == 1024
    assert migrated["top_k"] == 5
    assert migrate_config(migrated) == migrated


@pytest.mark.asyncio(loop_scope="session")
async def test_mixed_agent_and_version_migration_is_idempotent():
    async with AsyncSessionLocal() as db:
        agent = Agent(name="mixed-config", type="conversation", config=MIXED_CONFIG)
        db.add(agent)
        await db.flush()
        version = AgentVersion(agent_id=agent.id, version="v1", config=MIXED_CONFIG)
        db.add(version)
        await db.commit()
        agent_id, version_id = agent.id, version.id

    assert await migrate_agent_configs() == (1, 1)
    assert await migrate_agent_configs() == (0, 0)
    async with AsyncSessionLocal() as db:
        for row in (
            await db.get(Agent, agent_id),
            await db.get(AgentVersion, version_id),
        ):
            assert row.config == migrate_config(MIXED_CONFIG)
            assert row.config["system_prompt"] == "保留扁平提示词"
            assert row.config["temperature"] == 0
            assert row.config["rag_enabled"] is False


@pytest.mark.asyncio(loop_scope="session")
async def test_key_migration_normalizes_empty_values_and_preserves_ciphertexts(capsys):
    plaintext = "supplement-secret-key"
    existing = encrypt("configured-key")
    wrong_key = Fernet(Fernet.generate_key()).encrypt(b"foreign-secret-key").decode()
    values = [None, "", encrypt(""), plaintext, existing, wrong_key]
    async with AsyncSessionLocal() as db:
        providers = [
            ModelProvider(
                name=f"migration-key-{index}",
                type="custom",
                endpoint="https://example.test/v1",
                api_key=value,
            )
            for index, value in enumerate(values)
        ]
        db.add_all(providers)
        await db.commit()
        ids = [provider.id for provider in providers]

    assert await encrypt_provider_keys() == 3
    assert await encrypt_provider_keys() == 0
    async with AsyncSessionLocal() as db:
        service = ProviderService(db)
        for provider_id in ids[:3]:
            assert (await db.get(ModelProvider, provider_id)).api_key is None
            assert not (await service.get_provider(provider_id)).has_api_key
            assert await service.get_api_key(provider_id) is None
        stored_plain = (await db.get(ModelProvider, ids[3])).api_key
        assert stored_plain != plaintext
        assert decrypt(stored_plain) == plaintext
        assert (await service.get_provider(ids[3])).has_api_key
        assert (await db.get(ModelProvider, ids[4])).api_key == existing
        assert decrypt(existing) == "configured-key"
        assert (await db.get(ModelProvider, ids[5])).api_key == wrong_key

    output = capsys.readouterr().out
    assert str(ids[5]) in output
    for secret in [plaintext, existing, wrong_key, "foreign-secret-key", "configured-key"]:
        assert secret not in output
