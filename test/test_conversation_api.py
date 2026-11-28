import pytest


@pytest.mark.asyncio(loop_scope="session")
async def test_conversation_detail_annotation_feedback_and_downloads(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.conversation.model import Conversation, Message
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    async with AsyncSessionLocal() as db:
        user = User(
            username="conversation-owner",
            email="conversation-owner@example.com",
            hashed_password="x",
            is_superuser=True,
        )
        agent = Agent(name="conversation-agent", type="conversation", config={})
        db.add_all([user, agent])
        await db.flush()
        conv = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=user.id,
            source="debug",
            title="反馈测试",
            status="completed",
            tags=[],
        )
        db.add(conv)
        await db.flush()
        msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content="回答内容",
            status="success",
            trace=[{"event": "usage", "round": 1, "model": "test", "latency_ms": 12}],
        )
        db.add(msg)
        await db.commit()
        conv_id = conv.id
        msg_id = msg.id
        token = encode_jwt({"sub": str(user.id)})
    headers = {"Authorization": f"Bearer {token}"}
    detail = await client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert (
        detail.status_code == 200
        and detail.json()["data"]["messages"][0]["content"] == "回答内容"
    )
    trace = await client.get(f"/api/v1/messages/{msg_id}/trace", headers=headers)
    assert trace.json()["data"][0]["type"] == "llm"
    feedback = await client.post(
        f"/api/v1/messages/{msg_id}/feedback",
        headers=headers,
        json={"feedback": "dislike", "comment": "不够具体"},
    )
    assert feedback.json()["data"]["feedback"] == "dislike"
    annotation = await client.put(
        f"/api/v1/conversations/{conv_id}/annotation",
        headers=headers,
        json={"satisfaction": "negative", "tags": ["需跟进", "需跟进"]},
    )
    assert annotation.json()["data"]["tags"] == ["需跟进"]
    exported = await client.get(
        f"/api/v1/conversations/{conv_id}/export?format=markdown", headers=headers
    )
    assert (
        "回答内容" in exported.text
        and "filename*=UTF-8''conversation" in exported.headers["content-disposition"]
    )
    assert "\ufeff" not in exported.text


@pytest.mark.asyncio(loop_scope="session")
async def test_users_without_conversation_read_are_limited_to_their_own_rows(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.agent.model import Agent
    from src.modules.conversation.model import Conversation
    from src.modules.user.model import User
    from src.utils.jwt_utils import encode_jwt

    async with AsyncSessionLocal() as db:
        owner = User(
            username="conversation-mine-owner",
            email="conversation-mine-owner@example.com",
            hashed_password="x",
        )
        stranger = User(
            username="conversation-mine-stranger",
            email="conversation-mine-stranger@example.com",
            hashed_password="x",
        )
        agent = Agent(name="conversation-mine-agent", type="conversation", config={})
        db.add_all([owner, stranger, agent])
        await db.flush()
        own = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=owner.id,
            source="debug",
            title="我的记录",
            status="completed",
            tags=["mine-tag"],
        )
        other = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            user_id=stranger.id,
            source="debug",
            title="他人记录",
            status="completed",
            tags=[],
        )
        db.add_all([own, other])
        await db.commit()
        own_id = own.id
        token = encode_jwt({"sub": str(owner.id)})
    headers = {"Authorization": f"Bearer {token}"}
    denied = await client.get("/api/v1/conversations", headers=headers)
    mine = await client.get(
        "/api/v1/conversations",
        params={"mine": "true", "tag": "mine-tag"},
        headers=headers,
    )
    detail = await client.get(f"/api/v1/conversations/{other.id}", headers=headers)
    assert denied.status_code == 403
    assert (
        mine.json()["data"]["total"] == 1
        and mine.json()["data"]["items"][0]["id"] == own_id
    )
    assert detail.status_code == 403
