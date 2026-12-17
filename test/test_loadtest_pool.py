"""压测连接池瓶颈回归：准备结束不占连接，不能叠加两条连接。"""

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal, engine
from src.modules.agent.runtime import prepare_agent_chat
from src.modules.conversation.model import Message
from test.test_review_20261130 import resources


@pytest.mark.asyncio(loop_scope="session")
async def test_prepare_chat_releases_connection_before_model_stream():
    user, aid, *_ = await resources()
    async with AsyncSessionLocal() as db:
        context = await prepare_agent_chat(
            db, aid, user.id, message="first", conversation_id=None, use_draft=True
        )
        assert not db.in_transaction()
        assert engine.pool.checkedout() == 0
        second = await prepare_agent_chat(
            db,
            aid,
            user.id,
            message="second",
            conversation_id=context.conversation_id,
            use_draft=True,
        )
        assert not db.in_transaction() and engine.pool.checkedout() == 0
        assert second.history == [{"role": "user", "content": "first"}]
    async with AsyncSessionLocal() as db:
        records = list(
            (
                await db.scalars(
                    select(Message).where(
                        Message.conversation_id == context.conversation_id
                    )
                )
            ).all()
        )
        assert len(records) == 2
