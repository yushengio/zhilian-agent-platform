"""任务11：受限变量渲染、请求边界与会话冻结。"""

import pytest
from pydantic import ValidationError

from src.core.exceptions import BizException
from src.modules.agent.schema import AgentChatRequest, AgentConfigSchema
from src.modules.prompt.schema import PromptVariableSchema


def render(definitions, supplied=None, template="{{ name }} / {{n}} / {{flag}}"):
    from src.modules.agent.variables import render_prompt, resolve_variables

    values = resolve_variables(
        [PromptVariableSchema(**v) for v in definitions], supplied
    )
    return values, render_prompt(template, values, {v["name"] for v in definitions})


def test_defaults_override_and_single_pass():
    definitions = [
        dict(name="name", default_value="default"),
        dict(name="n", type="number", default_value="2"),
        dict(name="flag", type="boolean", default_value="false"),
    ]
    values, (text, warnings) = render(
        definitions, {"name": "{{n}}", "n": "3.5", "flag": True}
    )
    assert values == {"name": "{{n}}", "n": 3.5, "flag": True}
    assert text == "{{n}} / 3.5 / true" and warnings == []
    assert render(definitions)[0] == {"name": "default", "n": 2, "flag": False}


@pytest.mark.parametrize(
    "definition,value",
    [
        ({"name": "n", "type": "number"}, True),
        ({"name": "n", "type": "number"}, "nan"),
        ({"name": "n", "type": "number"}, "bad"),
        ({"name": "n", "type": "boolean"}, "1"),
        ({"name": "n", "type": "boolean"}, 1),
        ({"name": "n", "type": "string"}, 1),
    ],
)
def test_type_errors_are_business_errors(definition, value):
    with pytest.raises(BizException) as error:
        render([definition], {"n": value})
    assert error.value.code == 45010
    assert str(value) not in error.value.message or str(value) == "n"


def test_required_unknown_optional_and_literal_unknown_placeholder():
    with pytest.raises(BizException):
        render([{"name": "name"}])
    with pytest.raises(BizException):
        render([{"name": "name", "required": False}], {"extra": "secret"})
    values, (text, warnings) = render([{"name": "name", "required": False}])
    assert values == {} and text == " / {{n}} / {{flag}}"
    assert warnings == ["flag", "n"]


def test_config_and_request_limits():
    with pytest.raises(ValidationError):
        AgentConfigSchema(variables=[{"name": "bad-name"}])
    with pytest.raises(ValidationError):
        AgentConfigSchema(variables=[{"name": "a"}, {"name": "a"}])
    with pytest.raises(ValidationError):
        AgentConfigSchema(variables=[{"name": f"v{i}"} for i in range(21)])
    with pytest.raises(ValidationError):
        AgentChatRequest(message="hello", variables={"a": "x" * 2001})
    with pytest.raises(ValidationError):
        AgentChatRequest(message="hello", variables={f"v{i}": i for i in range(21)})
    with pytest.raises(ValidationError):
        AgentChatRequest(message="hello", variables={"a": []})
    assert AgentChatRequest(message="hello", variables={"a": False}).variables == {
        "a": False
    }


def test_empty_definitions_keep_legacy_prompt_literal():
    from src.modules.agent.variables import prepare_variables

    text, values, warnings = prepare_variables("{{ legacy }}", [], None)
    assert (text, values, warnings) == ("{{ legacy }}", None, [])


@pytest.mark.asyncio(loop_scope="session")
async def test_session_defaults_conflict_snapshot_rollback_and_sse(client, monkeypatch):
    from sqlalchemy import func, select

    from src.infra.database import AsyncSessionLocal
    from src.infra.llm_client import ChatChunk
    from src.modules.agent.model import Agent
    from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
    from src.modules.agent.schema import AgentUpdate, PublishRequest, RollbackRequest
    from src.modules.agent.service import AgentService
    from src.modules.conversation.model import Conversation, Message
    from test.test_review_20261130 import resources
    from test.test_security import token_for

    user, aid, *_ = await resources()

    async def prepare(values=None, cid=None, draft=False):
        async with AsyncSessionLocal() as db:
            return await prepare_agent_chat(
                db,
                aid,
                user.id,
                message="hello",
                conversation_id=cid,
                use_draft=draft,
                variables=values,
            )

    async with AsyncSessionLocal() as db:
        svc = AgentService(db)
        config = AgentConfigSchema(
            system_prompt="Hello {{name}} {{unknown}}",
            variables=[{"name": "name", "default_value": "旧值"}],
        )
        await svc.update_agent(aid, AgentUpdate(config=config))
        published = await svc.publish(aid, PublishRequest())
        await db.commit()
        old_version = published.version
        config.variables[0].default_value = "新值"
        await svc.update_agent(aid, AgentUpdate(config=config))
        await db.commit()
    context = await prepare()
    assert context.config.system_prompt == "Hello 旧值 {{unknown}}"
    async with AsyncSessionLocal() as db:
        conversation = await db.get(Conversation, context.conversation_id)
        assert conversation.variables == {"name": "旧值"}
    second = await prepare(cid=context.conversation_id)
    assert second.config.system_prompt == context.config.system_prompt
    with pytest.raises(BizException) as error:
        await prepare({"name": "冲突"}, context.conversation_id)
    assert error.value.code == 45011
    async with AsyncSessionLocal() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Message)
                .where(Message.conversation_id == context.conversation_id)
            )
            == 2
        )
        svc = AgentService(db)
        await svc.publish(aid, PublishRequest())
        restored = await svc.rollback(aid, RollbackRequest(version=old_version))
        await db.commit()
        assert restored.config["variables"][0]["default_value"] == "旧值"
    captured = []

    async def fake_stream(_target, messages, **kwargs):
        captured.append(messages[0]["content"])
        yield ChatChunk(content="ok")
        yield ChatChunk(done=True, usage={"prompt_tokens": 1, "completion_tokens": 1})

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", fake_stream)
    events = [e async for e in stream_agent_chat(context, "hello")]
    assert captured == ["Hello 旧值 {{unknown}}"]
    assert any(e.startswith("event: debug") and "unknown" in e for e in events)
    assert events[-1].startswith("event: done")
    headers = {"Authorization": "Bearer " + token_for(user)}
    detail = (
        await client.get(
            f"/api/v1/conversations/{context.conversation_id}", headers=headers
        )
    ).json()["data"]
    assert detail["variables"] == {"name": "旧值"}
    listing = (await client.get("/api/v1/conversations", headers=headers)).json()[
        "data"
    ]["items"]
    assert "variables" not in listing[0]
    debug = await client.post(
        f"/api/v1/agents/{aid}/chat",
        headers=headers,
        json={"message": "hello", "variables": {"name": "请求值"}},
    )
    assert "event: done" in debug.text
    from src.modules.api_key.service import create_api_key

    async with AsyncSessionLocal() as db:
        agent = await db.get(Agent, aid)
        agent.status = "active"
        await db.commit()
        _, key = await create_api_key(
            db,
            name="variables",
            agent_ids=[aid],
            rate_limit_per_minute=60,
            expires_in_days=None,
            created_by=user.id,
        )
    public = await client.post(
        f"/api/v1/open/agents/{aid}/chat",
        headers={"Authorization": "Bearer " + key},
        json={"message": "hello", "variables": {"name": "请求值"}},
    )
    assert "event: done" in public.text and "event: debug" not in public.text
    assert captured[-1] == captured[-2] == "Hello 请求值 {{unknown}}"
    for path, auth in [
        (f"/api/v1/agents/{aid}/chat", headers),
        (f"/api/v1/open/agents/{aid}/chat", {"Authorization": "Bearer " + key}),
    ]:
        result = await client.post(
            path,
            headers=auth,
            json={"message": "hello", "variables": {"extra": "secret"}},
        )
        assert result.json()["code"] == 45010


@pytest.mark.asyncio(loop_scope="session")
async def test_variable_failure_log_does_not_capture_locals(monkeypatch):
    from loguru import logger

    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
    from test.test_review_20261130 import resources

    user, aid, *_ = await resources()
    async with AsyncSessionLocal() as db:
        context = await prepare_agent_chat(
            db, aid, user.id, message="hello", conversation_id=None, use_draft=True
        )

    async def fail(*args, **kwargs):
        raise RuntimeError("mock error")
        yield

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", fail)
    records = []
    sink = logger.add(lambda message: records.append(message.record), level="ERROR")
    try:
        events = [e async for e in stream_agent_chat(context, "hello")]
    finally:
        logger.remove(sink)
    assert any(e.startswith("event: error") for e in events)
    assert records and all(r["exception"] is None for r in records)
