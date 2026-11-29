from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from src.infra.database import AsyncSessionLocal
from src.main import app  # noqa: F401
from src.modules.agent.model import Agent
from src.modules.analytics.api import analytics_export, evaluation
from src.modules.conversation.model import Conversation, Message
from src.modules.usage.model import LLMUsageLog


@pytest.mark.asyncio(loop_scope="session")
async def test_evaluation_uses_message_day_for_old_conversations_and_excludes_later_replies():
    day = date(2026, 11, 20)
    async with AsyncSessionLocal() as db:
        agent = Agent(name="跨日评估", type="conversation", config={})
        db.add(agent)
        await db.flush()
        conv = Conversation(
            agent_id=agent.id,
            agent_name=agent.name,
            agent_version="v1",
            source="debug",
            created_at=datetime(2026, 11, 19, 3),
            satisfaction="positive",
            tags=["旧会话"],
        )
        db.add(conv)
        await db.flush()
        db.add_all(
            [
                Message(
                    conversation_id=conv.id,
                    role="assistant",
                    feedback="like",
                    created_at=datetime(2026, 11, 20, 3),
                    latency_ms=100,
                ),
                Message(
                    conversation_id=conv.id,
                    role="assistant",
                    feedback="dislike",
                    created_at=datetime(2026, 11, 21, 3),
                    latency_ms=900,
                    status="error",
                ),
            ]
        )
        await db.commit()
        yesterday = (
            await evaluation(
                day - timedelta(days=1),
                day - timedelta(days=1),
                None,
                agent.id,
                None,
                db,
            )
        ).data
        today = (await evaluation(day, day, None, agent.id, None, db)).data
        assert yesterday["overview"]["feedback_count"] == 0
        assert today["overview"]["feedback_count"] == 1
        assert today["overview"]["avg_latency_ms"] == 100
        assert today["daily"] == [
            {"date": str(day), "likes": 1, "dislikes": 0, "like_rate": 1.0}
        ]
        assert today["recent_dislikes"] == []
        assert today["by_agent"][0]["feedback_count"] == 1
        assert today["by_agent"][0]["error_rate"] == 0
        # 会话标注仍按会话创建日统计，包含无回复的会话。
        assert yesterday["overview"]["annotated_conversation_count"] == 1
        assert today["overview"]["annotated_conversation_count"] == 0


@pytest.mark.parametrize("link_kind", ["assistant", "user", "legacy"])
@pytest.mark.asyncio(loop_scope="session")
async def test_evaluation_model_filter_matches_only_the_selected_reply_turn(link_kind):
    day = date(2026, 11, 20)
    async with AsyncSessionLocal() as db:
        conv = Conversation(
            agent_name="混合模型",
            agent_version="v1",
            source="debug",
            created_at=datetime(2026, 11, 20, 1),
        )
        db.add(conv)
        await db.flush()
        for model, feedback, hour in [(101, "like", 2), (202, "dislike", 3)]:
            user = Message(
                conversation_id=conv.id,
                role="user",
                content="问",
                created_at=datetime(2026, 11, 20, hour),
            )
            db.add(user)
            await db.flush()
            reply = Message(
                conversation_id=conv.id,
                role="assistant",
                feedback=feedback,
                model_name=f"m{model}",
                created_at=datetime(2026, 11, 20, hour, 1),
            )
            db.add(reply)
            await db.flush()
            message_id = {"assistant": reply.id, "user": user.id, "legacy": None}[
                link_kind
            ]
            db.add(
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    model_id=model,
                    model_name=f"m{model}",
                    status="success",
                    conversation_id=conv.id,
                    message_id=message_id,
                    created_at=reply.created_at,
                )
            )
        await db.commit()
        result = (await evaluation(day, day, None, None, 101, db)).data
        assert result["overview"]["feedback_count"] == 1
        assert result["overview"]["like_rate"] == 1
        assert result["daily"][0]["dislikes"] == 0
        assert result["recent_dislikes"] == []


@pytest.mark.asyncio(loop_scope="session")
async def test_legacy_model_filter_handles_interleaved_user_turns():
    day = date(2026, 11, 20)
    async with AsyncSessionLocal() as db:
        conv = Conversation(
            agent_name="并发旧对话",
            agent_version="v1",
            source="debug",
            created_at=datetime(2026, 11, 20, 1),
        )
        db.add(conv)
        await db.flush()
        users = [
            Message(conversation_id=conv.id, role="user", content="问")
            for _ in range(2)
        ]
        db.add_all(users)
        await db.flush()
        for user, model, feedback in zip(
            users, [101, 202], ["like", "dislike"], strict=True
        ):
            db.add(
                Message(
                    conversation_id=conv.id,
                    role="assistant",
                    model_name=f"m{model}",
                    feedback=feedback,
                    created_at=datetime(2026, 11, 20, 2),
                )
            )
            db.add(
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    conversation_id=conv.id,
                    message_id=user.id,
                    model_id=model,
                    model_name=f"m{model}",
                    status="success",
                    created_at=datetime(2026, 11, 20, 2),
                )
            )
        await db.commit()
        a = (await evaluation(day, day, None, None, 101, db)).data
        b = (await evaluation(day, day, None, None, 202, db)).data
        assert a["overview"]["feedback_count"] == 1 and a["overview"]["like_rate"] == 1
        assert b["overview"]["feedback_count"] == 1 and b["overview"]["like_rate"] == 0


@pytest.mark.parametrize("terminal", ["success", "error", "cancelled"])
@pytest.mark.asyncio(loop_scope="session")
async def test_runtime_links_each_models_usage_to_its_own_assistant_reply(
    monkeypatch, terminal
):
    import asyncio

    from sqlalchemy import select

    from src.core.exceptions import BizException
    from src.infra.llm_client import ChatChunk, LLMTarget
    from src.modules.agent.runtime import RuntimeContext, stream_agent_chat
    from src.modules.agent.schema import AgentConfigSchema
    from src.modules.usage.service import record_usage

    async def fake_stream(target, messages, *, usage_context, **kwargs):
        usage_context.model_id = target.model_db_id
        usage_context.model_name = target.model_name
        await record_usage(
            usage_context,
            kind="chat",
            prompt_tokens=1,
            completion_tokens=1,
            status=terminal,
        )
        if terminal == "cancelled":
            raise asyncio.CancelledError
        if terminal == "error":
            raise BizException(code=502, message="假模型失败")
        yield ChatChunk(
            content="回复",
            usage={"prompt_tokens": 1, "completion_tokens": 1},
            done=True,
        )

    monkeypatch.setattr("src.modules.agent.runtime.chat_stream", fake_stream)
    async with AsyncSessionLocal() as db:
        agent = Agent(name="并发归属", type="conversation", config={})
        db.add(agent)
        await db.flush()
        conv = Conversation(
            agent_id=agent.id, agent_name=agent.name, agent_version="v1", source="debug"
        )
        db.add(conv)
        await db.flush()
        users = [
            Message(conversation_id=conv.id, role="user", content="问")
            for _ in range(2)
        ]
        db.add_all(users)
        await db.commit()
        agent_id, conv_id = agent.id, conv.id
        user_ids = [user.id for user in users]
    # 两个提问先落库，再分别回复，复现交错顺序；模型同名也必须按确切 ID 归属。
    for model_id, user_id in zip([101, 202], user_ids, strict=True):
        context = RuntimeContext(
            agent_id=agent_id,
            agent_name="并发归属",
            agent_version="v1",
            user_id=None,
            config=AgentConfigSchema(),
            target=LLMTarget(
                provider_id=1,
                provider_type="custom",
                base_url="https://example.com",
                api_key=None,
                model_db_id=model_id,
                model_name="same-name",
                input_price=Decimal(0),
                output_price=Decimal(0),
                currency="CNY",
                capabilities=[],
            ),
            conversation_id=conv_id,
            user_message_id=user_id,
            history=[],
            tools=[],
        )
        if terminal == "cancelled":
            with pytest.raises(asyncio.CancelledError):
                _ = [event async for event in stream_agent_chat(context, "问")]
        else:
            _ = [event async for event in stream_agent_chat(context, "问")]
    async with AsyncSessionLocal() as db:
        replies = (
            await db.scalars(
                select(Message).where(Message.role == "assistant").order_by(Message.id)
            )
        ).all()
        usage = (await db.scalars(select(LLMUsageLog).order_by(LLMUsageLog.id))).all()
        assert len(replies) == len(usage) == 2
        assert [row.message_id for row in usage] == [reply.id for reply in replies]
        assert [reply.status for reply in replies] == [terminal, terminal]
        replies[0].feedback, replies[1].feedback = "like", "dislike"
        await db.commit()
        for model_id in [101, 202]:
            result = (
                await evaluation(None, None, "today", agent_id, model_id, db)
            ).data
            assert result["overview"]["avg_latency_ms"] == 0
            assert result["overview"]["feedback_count"] == 1
            assert result["overview"]["like_rate"] == (1 if model_id == 101 else 0)
            # 同名的另一模型回复不能重复计入，错误率也应与当前模型状态一致。
            assert result["by_agent"][0]["error_rate"] == (
                1 if terminal == "error" else 0
            )


@pytest.mark.parametrize("kind", ["usage", "cost", "evaluation"])
@pytest.mark.asyncio(loop_scope="session")
async def test_exports_preserve_agent_and_model_filters(kind):
    day = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        agent = Agent(name="导出筛选", type="conversation", config={})
        other = Agent(name="导出排除", type="conversation", config={})
        db.add_all([agent, other])
        await db.flush()
        for owner, model, amount, feedback in [
            (agent, 101, "2", "like"),
            (agent, 202, "5", "dislike"),
            (other, 101, "9", "dislike"),
        ]:
            conv = Conversation(
                agent_id=owner.id,
                agent_name=owner.name,
                agent_version="v1",
                source="debug",
            )
            db.add(conv)
            await db.flush()
            reply = Message(
                conversation_id=conv.id,
                role="assistant",
                feedback=feedback,
                model_name=f"m{model}",
            )
            db.add(reply)
            await db.flush()
            db.add(
                LLMUsageLog(
                    source="agent_debug",
                    kind="chat",
                    agent_id=owner.id,
                    conversation_id=conv.id,
                    message_id=reply.id,
                    model_id=model,
                    model_name=f"m{model}",
                    status="success",
                    cost=Decimal(amount),
                )
            )
        await db.commit()
        response = await analytics_export(
            kind, start_date=day, end_date=day, agent_id=agent.id, model_id=101, db=db
        )
        content = "".join([chunk async for chunk in response.body_iterator])
        if kind == "cost":
            assert ",2.000000," in content
            assert ",7.000000," not in content
        elif kind == "usage":
            assert f"{day},1," in content
        else:
            assert f"{day},1,0,1.0" in content


@pytest.mark.asyncio(loop_scope="session")
async def test_invalid_export_dates_return_the_report_validation_error():
    async with AsyncSessionLocal() as db:
        result = await analytics_export("usage", start_date=date(2026, 11, 20), db=db)
        assert result.code == 400


@pytest.mark.asyncio(loop_scope="session")
async def test_dashboard_links_model_failures_and_unresolved_rule_events():
    from src.modules.alert.model import AlertEvent
    from src.modules.analytics.dashboard_api import recent_alerts

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    async with AsyncSessionLocal() as db:
        db.add(
            LLMUsageLog(
                source="model_test",
                kind="chat",
                model_name="m",
                status="error",
                error_type="timeout",
            )
        )
        for status in ["firing", "acknowledged", "resolved"]:
            db.add(
                AlertEvent(
                    rule_name=status,
                    severity="critical" if status == "firing" else "warning",
                    metric_value=2,
                    threshold=1,
                    message=f"rule-{status}",
                    status=status,
                    created_at=now - timedelta(days=2),
                )
            )
        await db.commit()
        result = (await recent_alerts(db)).data
        failure = next(item for item in result if "模型调用失败" in item["message"])
        assert failure["link"] == "/analytics"
        events = [item for item in result if item["message"].startswith("rule-")]
        assert {item["message"] for item in events} == {
            "rule-firing",
            "rule-acknowledged",
        }
        assert all(item["link"] == "/system/alerts" for item in events)
        assert (
            next(item for item in events if item["message"] == "rule-firing")["level"]
            == "error"
        )
