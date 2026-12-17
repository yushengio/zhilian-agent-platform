"""发布快照、并发发布和回滚事务边界。"""

import asyncio

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.schema import AgentUpdate, PublishRequest
from src.modules.agent.service import AgentService
from src.modules.model.model import LLMModel
from test.test_review_20261130 import prepare, resources
from test.test_security import token_for

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_legacy_model_choice_is_captured_before_draft_change():
    user, aid, ma, mb, _ = await resources()
    async with AsyncSessionLocal() as db:
        db.add(
            AgentVersion(
                agent_id=aid,
                version="v0.2",
                config={"system_prompt": "legacy"},
                is_current=True,
            )
        )
        agent = await db.get(Agent, aid)
        agent.version = "v0.2"
        await db.commit()
        await AgentService(db).update_agent(aid, AgentUpdate(model_id=mb))
        await db.commit()
    context = await prepare(aid, user.id, use_draft=False)
    assert context.target.model_db_id == ma
    async with AsyncSessionLocal() as db:
        version = (await AgentService(db).get_versions(aid))[0]
        assert version.model_selection_source == "legacy_current"
        assert version.model_id == ma


async def test_published_model_is_protected_after_draft_switch(client):
    user, aid, ma, mb, _ = await resources()
    headers = {"Authorization": "Bearer " + token_for(user)}
    await client.post(f"/api/v1/agents/{aid}/publish", headers=headers, json={})
    await client.put(f"/api/v1/agents/{aid}", headers=headers, json={"model_id": mb})
    assert (await client.delete(f"/api/v1/models/{ma}", headers=headers)).json()[
        "code"
    ] == 409


@pytest.mark.parametrize("kind", ["agents", "prompts"])
async def test_concurrent_publish_keeps_unique_versions_and_single_current(
    client, kind
):
    from src.modules.prompt.model import PromptVersion
    from src.modules.prompt.schema import PublishRequest as PromptPublish
    from src.modules.prompt.service import PromptService

    user, aid, *_ = await resources()
    if kind == "prompts":
        result = (
            await client.post(
                "/api/v1/prompts",
                headers={"Authorization": "Bearer " + token_for(user)},
                json={"name": "concurrent", "content": "synthetic"},
            )
        ).json()
        aid = result["data"]["id"]

    ready = 0
    gate = asyncio.Event()

    async def publish():
        nonlocal ready
        async with AsyncSessionLocal() as db:
            # 先建立一致性读视图，验证等待父锁后版本查询使用当前读而非旧快照。
            await db.scalars(
                select(AgentVersion if kind == "agents" else PromptVersion)
            )
            ready += 1
            if ready == 2:
                gate.set()
            await gate.wait()
            if kind == "agents":
                await AgentService(db).publish(aid, PublishRequest())
            else:
                await PromptService(db).publish(aid, PromptPublish())
            await db.commit()

    await asyncio.wait_for(asyncio.gather(publish(), publish()), 15)
    async with AsyncSessionLocal() as db:
        model = AgentVersion if kind == "agents" else PromptVersion
        column = model.agent_id if kind == "agents" else model.prompt_id
        versions = (await db.scalars(select(model).where(column == aid))).all()
        assert len({item.version for item in versions}) == 2
        assert sum(item.is_current for item in versions) == 1


async def test_default_model_selection_is_distinct_from_draft_model():
    user, aid, ma, mb, _ = await resources()
    async with AsyncSessionLocal() as db:
        agent = await db.get(Agent, aid)
        agent.model_id = None
        model = await db.get(LLMModel, ma)
        model.is_default = True
        await db.commit()
        await AgentService(db).publish(aid, PublishRequest())
        await db.commit()
        await AgentService(db).update_agent(aid, AgentUpdate(model_id=mb))
        await db.commit()
    assert (await prepare(aid, user.id, use_draft=False)).target.model_db_id == ma


async def test_explicit_null_model_selection_restores_default_mode(client):
    user, aid, *_ = await resources()
    response = (
        await client.put(
            f"/api/v1/agents/{aid}",
            headers={"Authorization": "Bearer " + token_for(user)},
            json={"model_id": None},
        )
    ).json()
    assert response["code"] == 200 and response["data"]["model_id"] is None
