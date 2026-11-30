"""会话费用按原始账单币种展示，兼容缓存只保存人民币金额。"""

import csv
import io
import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import ChatChunk, LLMOutputLimitError
from src.modules.agent.runtime import _sync_conversation_usage, stream_agent_chat
from src.modules.conversation.model import Conversation, Message
from src.modules.usage.model import LLMUsageLog
from src.modules.usage.service import record_usage
from test.test_review_20261130 import install_stream_mock, prepare, resources
from test.test_security import add_user, token_for

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _amounts(mapping):
    return {currency: Decimal(str(amount)) for currency, amount in mapping.items()}


async def _conversation(db, uid, *, title="费用会话", cache="3", message_cache="3"):
    conv = Conversation(
        agent_name="合成Agent",
        agent_version="v1",
        user_id=uid,
        source="debug",
        title=title,
        status="completed",
        tags=[],
        total_cost=Decimal(cache),
    )
    db.add(conv)
    await db.flush()
    msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content="合成回答",
        cost=Decimal(message_cache),
        status="success",
    )
    db.add(msg)
    await db.flush()
    return conv, msg


def _usage(cid, mid, currency, cost, *, tokens=10):
    return LLMUsageLog(
        source="agent_debug",
        kind="chat",
        model_name="synthetic",
        conversation_id=cid,
        message_id=mid,
        currency=currency,
        cost=Decimal(cost),
        total_tokens=tokens,
        status="success",
    )


async def test_conversation_detail_and_csv_keep_usd_and_cny_separate(client):
    user = await add_user("currency-owner", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        conv, msg = await _conversation(db, user.id)
        cid, mid = conv.id, msg.id
        db.add_all([_usage(cid, mid, "USD", "1"), _usage(cid, mid, "CNY", "2")])
        await db.commit()
    payload = (
        await client.get(f"/api/v1/conversations/{cid}", headers=headers)
    ).json()["data"]
    assert payload["currency"] == "CNY" and Decimal(payload["total_cost"]) == 2
    assert _amounts(payload["costs_by_currency"]) == {
        "USD": Decimal(1),
        "CNY": Decimal(2),
    }
    assert payload["cost_source"] == "usage_logs"
    msg = payload["messages"][0]
    assert msg["currency"] == "CNY" and Decimal(msg["cost"]) == 2
    assert _amounts(msg["costs_by_currency"]) == {"USD": Decimal(1), "CNY": Decimal(2)}
    exported = await client.post(
        "/api/v1/conversations/export", headers=headers, json={}
    )
    rows = list(csv.DictReader(io.StringIO(exported.text.lstrip("\ufeff"))))
    assert {(row["currency"], Decimal(row["total_cost"])) for row in rows} == {
        ("USD", Decimal(1)),
        ("CNY", Decimal(2)),
    }


async def test_missing_raw_usage_reports_legacy_cache_as_unknown(client):
    user = await add_user("currency-legacy", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        conv, _ = await _conversation(db, user.id, cache="9", message_cache="9")
        cid = conv.id
        await db.commit()
    payload = (
        await client.get(f"/api/v1/conversations/{cid}", headers=headers)
    ).json()["data"]
    assert payload["currency"] == "CNY" and Decimal(payload["total_cost"]) == 0
    assert _amounts(payload["costs_by_currency"]) == {"UNKNOWN": Decimal(9)}
    assert payload["cost_source"] == "legacy_cache"
    msg = payload["messages"][0]
    assert Decimal(msg["cost"]) == 0 and msg["currency"] == "CNY"
    assert _amounts(msg["costs_by_currency"]) == {"UNKNOWN": Decimal(9)}
    assert msg["cost_source"] == "legacy_cache"


async def test_json_conversation_export_keeps_currency_maps_and_utc_dates(client):
    user = await add_user("currency-json-export", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        conv, msg = await _conversation(db, user.id)
        cid, mid = conv.id, msg.id
        db.add_all([_usage(cid, mid, "USD", "1"), _usage(cid, mid, "CNY", "2")])
        await db.commit()
    response = await client.get(
        f"/api/v1/conversations/{cid}/export?format=json", headers=headers
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["created_at"].endswith("Z")
    assert payload["messages"][0]["created_at"].endswith("Z")
    expected = {"USD": Decimal(1), "CNY": Decimal(2)}
    assert _amounts(payload["costs_by_currency"]) == expected
    assert _amounts(payload["messages"][0]["costs_by_currency"]) == expected
    assert payload["currency"] == "CNY" and Decimal(payload["total_cost"]) == 2


async def test_user_linked_legacy_usage_is_not_guessed_or_counted_twice(client):
    user = await add_user("currency-user-linked", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        conv, assistant = await _conversation(db, user.id, cache="2", message_cache="2")
        question = Message(
            conversation_id=conv.id, role="user", content="旧提问", cost=0
        )
        db.add(question)
        await db.flush()
        db.add(_usage(conv.id, question.id, "USD", "2"))
        cid, aid, qid = conv.id, assistant.id, question.id
        await db.commit()
    payload = (
        await client.get(f"/api/v1/conversations/{cid}", headers=headers)
    ).json()["data"]
    assert _amounts(payload["costs_by_currency"]) == {"USD": Decimal(2)}
    messages = {msg["id"]: msg for msg in payload["messages"]}
    assert _amounts(messages[qid]["costs_by_currency"]) == {"USD": Decimal(2)}
    assert _amounts(messages[aid]["costs_by_currency"]) == {"UNKNOWN": Decimal(2)}


async def test_conversation_cost_sort_uses_cny_bill_instead_of_legacy_cache(client):
    user = await add_user("currency-sort", superuser=True)
    headers = {"Authorization": "Bearer " + token_for(user)}
    async with AsyncSessionLocal() as db:
        usd, usd_message = await _conversation(db, user.id, title="美元", cache="1000")
        cny, cny_message = await _conversation(db, user.id, title="人民币", cache="2")
        db.add_all(
            [
                _usage(usd.id, usd_message.id, "USD", "1000"),
                _usage(cny.id, cny_message.id, "CNY", "2"),
            ]
        )
        expected_id = cny.id
        await db.commit()
    items = (
        await client.get("/api/v1/conversations?sort=total_cost", headers=headers)
    ).json()["data"]["items"]
    assert items[0]["id"] == expected_id


async def test_runtime_usage_cache_only_sums_cny_but_tokens_include_all_currencies():
    async with AsyncSessionLocal() as db:
        conv, msg = await _conversation(db, None)
        db.add_all(
            [
                _usage(conv.id, msg.id, "USD", "1", tokens=20),
                _usage(conv.id, msg.id, "CNY", "2", tokens=30),
            ]
        )
        await db.flush()
        await _sync_conversation_usage(db, conv)
        assert conv.total_tokens == 50 and conv.total_cost == Decimal(2)


@pytest.mark.parametrize("outcome", ["success", "cancelled", "output_limit"])
async def test_usd_runtime_keeps_cny_caches_zero_and_emits_explicit_currency(
    monkeypatch, outcome
):
    user, aid, *_ = await resources()
    install_stream_mock(monkeypatch)
    context = await prepare(aid, user.id)
    context.target.currency = "USD"
    context.target.input_price = Decimal("2")
    context.target.output_price = Decimal("0")
    if outcome == "output_limit":

        async def truncated(target, *args, **kwargs):
            await record_usage(
                kwargs["usage_context"],
                kind="chat",
                prompt_tokens=1000,
                cost=Decimal(2),
                currency="USD",
                status="error",
            )
            if False:
                yield ChatChunk()
            raise LLMOutputLimitError(
                ChatChunk(
                    usage={"prompt_tokens": 1000, "completion_tokens": 0}, done=True
                )
            )

        monkeypatch.setattr("src.modules.agent.runtime.chat_stream", truncated)
    stream = stream_agent_chat(context, "next")
    events = []
    if outcome == "cancelled":
        async for event in stream:
            events.append(event)
            if event.startswith("event: token"):
                break
        await stream.aclose()
    else:
        events = [event async for event in stream]
        done = json.loads(
            next(
                event.split("data: ", 1)[1]
                for event in events
                if event.startswith("event: done")
            )
        )
        assert done["currency"] == "USD"
        assert _amounts(done["costs_by_currency"]) == {"USD": Decimal(done["cost"])}
        assert done["status"] == ("error" if outcome == "output_limit" else "success")
    async with AsyncSessionLocal() as db:
        conv = await db.get(Conversation, context.conversation_id)
        assistants = list(
            (
                await db.scalars(
                    select(Message).where(
                        Message.conversation_id == conv.id, Message.role == "assistant"
                    )
                )
            ).all()
        )
        logs = list(
            (
                await db.scalars(
                    select(LLMUsageLog).where(LLMUsageLog.conversation_id == conv.id)
                )
            ).all()
        )
        assert assistants and all(msg.cost == 0 for msg in assistants)
        assert conv.total_cost == 0
        assert logs and {log.currency for log in logs} == {"USD"}
        assert sum(log.cost for log in logs) > 0
        assert conv.total_tokens == sum(log.total_tokens for log in logs)
