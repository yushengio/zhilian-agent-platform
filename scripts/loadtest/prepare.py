"""幂等准备及清理带专用前缀的压测数据；Key仅存忽略的manifest。"""

import argparse
import asyncio
import json
from pathlib import Path

from scripts.loadtest.environment import assert_isolated, configure

PREFIX = "cg_loadtest_"


async def prepare(manifest: Path, key_count=8, mock_url="http://127.0.0.1:8091/v1"):
    settings = assert_isolated()
    from sqlalchemy import select

    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent, AgentVersion
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.agent.version_snapshot import snapshot_config
    from src.modules.api_key.model import ApiKey
    from src.modules.api_key.service import generate_api_key, hash_api_key
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.provider.service import ProviderService
    from src.modules.tool.builtins.registry import sync_builtins
    from src.modules.tool.model import Tool
    from src.modules.user.model import User

    previous = (
        json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    )
    async with AsyncSessionLocal() as db:
        await ProviderService(db).validate_endpoint(mock_url, "local")
        provider = await db.scalar(
            select(ModelProvider).where(ModelProvider.name == PREFIX + "provider")
        )
        if provider is None:
            provider = ModelProvider(
                name=PREFIX + "provider",
                type="local",
                endpoint=mock_url,
                status="connected",
            )
            db.add(provider)
            await db.flush()
        if provider.type != "local":
            raise RuntimeError("压测供应商类型异常")
        provider.endpoint = mock_url
        model = await db.scalar(
            select(LLMModel).where(LLMModel.model_id == PREFIX + "model")
        )
        if model is None:
            model = LLMModel(
                name=PREFIX + "model",
                model_id=PREFIX + "model",
                provider_id=provider.id,
                capabilities="streaming,function_call",
                context_length=32000,
                input_price=0,
                output_price=0,
                currency="CNY",
                status="available",
            )
            db.add(model)
            await db.flush()
        user = await db.scalar(select(User).where(User.username == PREFIX + "owner"))
        if user is None:
            user = User(
                username=PREFIX + "owner",
                email="loadtest@example.test",
                hashed_password="not-a-login-hash",
                is_active=True,
            )
            db.add(user)
            await db.flush()
        await sync_builtins(db)
        await db.flush()
        tool = await db.scalar(select(Tool).where(Tool.name == "calculator"))
        if tool.status != "enabled":
            raise RuntimeError("calculator已禁用，请使用干净测试库")
        agents = {}
        for scene in ["S1", "S2"]:
            name = PREFIX + scene
            agent = await db.scalar(select(Agent).where(Agent.name == name))
            cfg = AgentConfigSchema(
                system_prompt="本地压测合成回答。",
                max_tokens=512,
                timeout=120,
                tools_enabled=scene == "S2",
                tool_ids=[tool.id] if scene == "S2" else [],
            ).model_dump()
            if agent is None:
                agent = Agent(
                    name=name,
                    type="conversation",
                    model_id=model.id,
                    config=cfg,
                    status="active",
                    version="v0.1",
                )
                db.add(agent)
                await db.flush()
            agent.config = cfg
            agent.status = "active"
            version = await db.scalar(
                select(AgentVersion).where(
                    AgentVersion.agent_id == agent.id, AgentVersion.is_current.is_(True)
                )
            )
            if version is None:
                db.add(
                    AgentVersion(
                        agent_id=agent.id,
                        version="v0.1",
                        config=snapshot_config(cfg, model.id),
                        is_current=True,
                    )
                )
            else:
                version.config = snapshot_config(cfg, model.id)
            agents[scene] = agent.id
        keys = []
        for index in range(key_count):
            name = PREFIX + f"key_{index}"
            entity = await db.scalar(select(ApiKey).where(ApiKey.name == name))
            raw = next(
                (
                    k
                    for k in previous.get("keys", [])
                    if entity and hash_api_key(k) == entity.key_hash
                ),
                None,
            )
            if raw is None:
                raw = generate_api_key()
                if entity is None:
                    entity = ApiKey(
                        name=name,
                        key_hash=hash_api_key(raw),
                        key_prefix=raw[:12],
                        agent_ids=list(agents.values()),
                        rate_limit_per_minute=10000,
                        status="active",
                        created_by=user.id,
                    )
                    db.add(entity)
                else:
                    entity.key_hash = hash_api_key(raw)
                    entity.key_prefix = raw[:12]
            entity.agent_ids = list(agents.values())
            entity.rate_limit_per_minute = 10000
            keys.append(raw)
        await db.commit()
    payload = {
        "agents": agents,
        "keys": keys,
        "mock_url": mock_url,
        "database": settings.DB_NAME,
        "redis_db": settings.REDIS_DB,
    }
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "agents": agents,
        "key_count": len(keys),
        "database": settings.DB_NAME,
        "redis_db": settings.REDIS_DB,
    }


async def cleanup():
    assert_isolated()
    from sqlalchemy import delete, select

    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent, AgentVersion
    from src.modules.api_key.model import ApiKey
    from src.modules.conversation.model import Conversation, Message
    from src.modules.model.model import LLMModel
    from src.modules.provider.model import ModelProvider
    from src.modules.tool.model import ToolCallLog
    from src.modules.usage.model import LLMUsageLog
    from src.modules.user.model import User

    async with AsyncSessionLocal() as db:
        key_ids = list(
            (
                await db.scalars(
                    select(ApiKey.id).where(
                        ApiKey.name.startswith(PREFIX + "key_", autoescape=True)
                    )
                )
            ).all()
        )
        ids = list(
            (
                await db.scalars(
                    select(Agent.id).where(
                        Agent.name.in_([PREFIX + "S1", PREFIX + "S2"])
                    )
                )
            ).all()
        )
        if ids:
            cids = list(
                (
                    await db.scalars(
                        select(Conversation.id).where(Conversation.agent_id.in_(ids))
                    )
                ).all()
            )
            await db.execute(delete(LLMUsageLog).where(LLMUsageLog.agent_id.in_(ids)))
            await db.execute(delete(ToolCallLog).where(ToolCallLog.agent_id.in_(ids)))
            if cids:
                await db.execute(
                    delete(Message).where(Message.conversation_id.in_(cids))
                )
                await db.execute(delete(Conversation).where(Conversation.id.in_(cids)))
            await db.execute(delete(AgentVersion).where(AgentVersion.agent_id.in_(ids)))
            await db.execute(delete(Agent).where(Agent.id.in_(ids)))
        await db.execute(
            delete(ApiKey).where(
                ApiKey.name.startswith(PREFIX + "key_", autoescape=True)
            )
        )
        await db.execute(delete(LLMModel).where(LLMModel.model_id == PREFIX + "model"))
        await db.execute(
            delete(ModelProvider).where(ModelProvider.name == PREFIX + "provider")
        )
        await db.execute(delete(User).where(User.username == PREFIX + "owner"))
        await db.commit()
    from src.infra.redis_cache import _redis_client

    for key_id in key_ids:
        await _redis_client.delete(
            f"apikey:usage:{key_id}", f"apikey:last-used:{key_id}"
        )
        async for key in _redis_client.scan_iter(match=f"ratelimit:apikey:{key_id}:*"):
            await _redis_client.delete(key)


async def cli(args):
    try:
        if args.cleanup:
            await cleanup()
            print("已清理专用压测数据")
        else:
            print(json.dumps(await prepare(args.manifest), ensure_ascii=False))
    finally:
        from src.infra.database import engine
        from src.infra.redis_cache import _redis_client

        await engine.dispose()
        await _redis_client.aclose()


if __name__ == "__main__":
    configure()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest", type=Path, default=Path(".cache/loadtest/manifest.json")
    )
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()
    asyncio.run(cli(args))
