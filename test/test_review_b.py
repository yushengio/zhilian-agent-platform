import asyncio
import io
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.infra.redis_cache import _redis_client as redis
from src.modules.knowledge.model import Document
from test.fakes import FakeMilvus
from test.test_knowledge_rag import _create_kb_document
from test.test_security import add_user, token_for


def install_pipeline(monkeypatch):
    from src.modules.knowledge.processing import pipeline
    fake = FakeMilvus()
    monkeypatch.setattr(pipeline, "download_file", lambda _: b"Project guide. More text for testing.")
    async def embed(texts, **kwargs):
        return SimpleNamespace(vectors=[[1.0] + [0.0] * (kwargs["dimensions"] - 1) for _ in texts])
    monkeypatch.setattr(pipeline, "embed_texts", embed)
    for name in ("ensure_collection", "upsert_segments", "delete_by_segment_ids", "drop_collection"):
        monkeypatch.setattr(pipeline.milvus_client, name, getattr(fake, name))
    return pipeline


@pytest.mark.asyncio(loop_scope="session")
async def test_b1_retry_reindex_read_committed_pending_and_complete(client, monkeypatch):
    pipeline = install_pipeline(monkeypatch)
    user = await add_user("review-index", superuser=True)
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db)
        doc.status = "failed"
        await db.commit()
        kb_id, doc_id = kb.id, doc.id
    observed = []
    original = pipeline.process_document
    async def process(did, *, only_pending=False):
        async with AsyncSessionLocal() as db:
            observed.append((await db.get(Document, did)).status)
        await original(did, only_pending=only_pending)
    monkeypatch.setattr("src.modules.knowledge.service.process_document", process)
    headers = {"Authorization": f"Bearer {token_for(user)}"}
    for path in (f"/api/v1/knowledge-bases/{kb_id}/documents/{doc_id}/retry", f"/api/v1/knowledge-bases/{kb_id}/reindex"):
        response = await asyncio.wait_for(client.post(path, headers=headers), timeout=10)
        assert response.json()["code"] == 200
        async with AsyncSessionLocal() as db:
            assert (await db.get(Document, doc_id)).status == "completed"
    assert observed == ["pending", "pending"]


@pytest.mark.asyncio(loop_scope="session")
async def test_b1_delete_side_effects_only_after_commit(monkeypatch):
    from fastapi import BackgroundTasks

    from src.modules.knowledge.service import KnowledgeService
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db)
        await db.commit()
        svc = KnowledgeService(db)
        deletion = AsyncMock()
        monkeypatch.setattr(svc, "_delete_milvus_document", deletion)
        tasks = BackgroundTasks()
        monkeypatch.setattr(db, "commit", AsyncMock(side_effect=RuntimeError("commit failed")))
        with pytest.raises(RuntimeError, match="commit failed"):
            await svc.delete_document(kb.id, doc.id, tasks)
        await tasks()
        assert not deletion.called
        await db.rollback()
        assert not deletion.called


@pytest.mark.asyncio(loop_scope="session")
async def test_b2_recovers_abandoned_lock(monkeypatch):
    pipeline = install_pipeline(monkeypatch)
    async with AsyncSessionLocal() as db:
        _, doc = await _create_kb_document(db)
        doc.status = "processing"
        await db.commit()
        did = doc.id
    await redis.set(f"kb:doc:{did}:lock", "dead-owner", px=1)
    for _ in range(100):
        if not await redis.exists(f"kb:doc:{did}:lock"):
            break
        await asyncio.sleep(0.01)
    assert not await redis.exists(f"kb:doc:{did}:lock")
    assert await pipeline.recover_pending_documents() == 1
    for _ in range(100):
        await asyncio.sleep(0.03)
        async with AsyncSessionLocal() as db:
            if (await db.get(Document, did)).status == "completed":
                break
    else:
        pytest.fail("recovered document did not complete")


def test_b3_tokenizer_offline_fallback(monkeypatch):
    import tiktoken

    from src.modules.knowledge.processing import parsers
    def offline(*args):
        raise OSError("offline")
    monkeypatch.setattr(tiktoken, "get_encoding", offline)
    assert parsers.count_tokens("12345") == 3
    assert parsers.count_tokens("") == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_b3_document_completes_with_offline_tokenizer(monkeypatch):
    import tiktoken
    pipeline = install_pipeline(monkeypatch)
    monkeypatch.setattr(tiktoken, "get_encoding", lambda *_: (_ for _ in ()).throw(OSError("offline")))
    async with AsyncSessionLocal() as db:
        _, doc = await _create_kb_document(db)
        await db.commit()
        did = doc.id
    await pipeline.process_document(did)
    async with AsyncSessionLocal() as db:
        assert (await db.get(Document, did)).status == "completed"


@pytest.mark.asyncio(loop_scope="session")
async def test_b4_publishing_active_and_start_requires_version():
    from src.core.exceptions import BizException
    from src.modules.agent.model import Agent
    from src.modules.agent.schema import PublishRequest
    from src.modules.agent.service import AgentService
    async with AsyncSessionLocal() as db:
        agent = Agent(name="review lifecycle", type="conversation", config={}, status="inactive", version="v0.1")
        db.add(agent)
        await db.flush()
        svc = AgentService(db)
        with pytest.raises(BizException):
            await svc.start_agent(agent.id)
        agent.status = "active"
        await svc.publish(agent.id, PublishRequest(changelog="test"))
        assert agent.status == "active"


def test_b6_sentence_spacing_decimal_and_chinese():
    from src.modules.knowledge.processing.chunker import chunk_text
    assert chunk_text("I like it. You too. We agree on this.", "sentence", 100, 0) == ["I like it. You too. We agree on this."]
    assert chunk_text("Pi is 3.14 and good.", "sentence", 100, 0) == ["Pi is 3.14 and good."]
    assert chunk_text("第一句。第二句！", "sentence", 100, 0) == ["第一句。第二句！"]
    assert any("3.14" in part for part in chunk_text("Value 3.14 here", "fixed", 9, 0))


def test_b7_gbk_csv_and_zip_bomb(monkeypatch):
    from src.modules.knowledge.processing import parsers
    result = parsers.parse("姓名,年龄\n张三,20\n李四,30".encode("gbk"), "csv")
    assert "张三" in result and "姓名" in result
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"x" * 100)
    original = zipfile.ZipFile.infolist
    def oversized(self):
        items = original(self)
        for item in items:
            item.file_size = 201 * 1024 * 1024
        return items
    monkeypatch.setattr(zipfile.ZipFile, "infolist", oversized)
    with pytest.raises(ValueError, match="解压"):
        parsers.parse(archive.getvalue(), "docx")


@pytest.mark.asyncio(loop_scope="session")
async def test_b8_cancelled_is_not_error_in_aggregates_and_alerts():
    from src.modules.alert.model import AlertRule
    from src.modules.alert.service import calculate_metric
    from src.modules.analytics.api import _usage
    from src.modules.analytics.model import UsageDailyStat
    from src.modules.analytics.service import normalize_record, rebuild_daily_stats
    from src.modules.usage.model import LLMUsageLog
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        db.add_all([LLMUsageLog(source="agent_debug", kind="chat", model_name="review", status=status, latency_ms=10, prompt_tokens=1, completion_tokens=1, total_tokens=2, cost=0) for status in ["success"]*5 + ["cancelled"]*2 + ["error"]])
        await db.commit()
        usage = await _usage(db, today, today)
        assert usage["overview"]["success_rate"] == round(5/6, 4)
        rule = AlertRule(metric="error_rate", window_minutes=30)
        rate, samples = await calculate_metric(db, rule)
        assert float(rate) == pytest.approx(100/6)
        assert samples == 6
        await rebuild_daily_stats(today, today, db)
        row = await db.scalar(select(UsageDailyStat))
        assert row.error_count == 1
        assert normalize_record(row)["cancelled_count"] == 2


@pytest.mark.asyncio(loop_scope="session")
async def test_b9_alert_samples_and_updated_document():
    from src.modules.alert.model import AlertEvent, AlertRule
    from src.modules.alert.service import calculate_metric, evaluate_alert_rules
    from src.modules.usage.model import LLMUsageLog
    async with AsyncSessionLocal() as db:
        rule = AlertRule(name="cost", metric="cost_daily", operator="gt", threshold=1, min_samples=100)
        sparse = AlertRule(name="sparse", metric="error_rate", operator="gt", threshold=1, min_samples=100)
        db.add_all([rule, sparse, LLMUsageLog(source="test", kind="chat", model_name="test", status="success", cost=100)])
        await db.flush()
        event = AlertEvent(rule_id=sparse.id, rule_name=sparse.name, severity="warning", metric_value=50, threshold=1, message="existing", status="firing")
        db.add(event)
        _, doc = await _create_kb_document(db)
        doc.status = "failed"
        doc.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=3)
        await db.commit()
        assert (await calculate_metric(db, AlertRule(metric="document_failed", window_minutes=30)))[0] == 1
        await evaluate_alert_rules(db)
        assert event.status == "firing"
        assert await db.scalar(select(AlertEvent.id).where(AlertEvent.rule_id == rule.id))


@pytest.mark.asyncio(loop_scope="session")
async def test_b5_global_rrf_ranks_related_second_before_unrelated_first(monkeypatch):
    from src.modules.knowledge import retrieval
    from src.modules.knowledge.model import Segment
    from src.modules.knowledge.retrieval import retrieve
    async with AsyncSessionLocal() as db:
        kb1, doc1 = await _create_kb_document(db)
        kb2, doc2 = await _create_kb_document(db)
        doc1.status = doc2.status = "completed"
        segments = []
        for kb, doc, position in [(kb1, doc1, 0), (kb1, doc1, 1), (kb2, doc2, 0)]:
            seg = Segment(knowledge_base_id=kb.id, document_id=doc.id, position=position, content="test", content_hash=str(len(segments)), embedding_status="indexed")
            db.add(seg)
            segments.append(seg)
        await db.flush()
        async def embed(*args, **kwargs):
            return SimpleNamespace(vectors=[[1.0]*kwargs["dimensions"]])
        async def hits(kid, *args):
            return [{"id":segments[0].id,"distance":0.95},{"id":segments[1].id,"distance":0.8}] if kid == kb1.id else [{"id":segments[2].id,"distance":0.01}]
        monkeypatch.setattr(retrieval,"embed_texts",embed)
        monkeypatch.setattr(retrieval.milvus_client,"search_dense",hits)
        monkeypatch.setattr(retrieval.milvus_client,"search_sparse",hits)
        result=await retrieve(db,[kb1.id,kb2.id],"test",strategy="hybrid",top_k=3,similarity_threshold=0,usage_ctx=None)
        assert [r.segment_id for r in result] == [s.id for s in segments]


def test_b3_trim_history_preserves_reference_results_and_linear_calls(monkeypatch):
    import json

    from src.modules.agent import runtime
    history = [{"role": role, "content": f"turn {i} " * 10} for i in range(12) for role in ("user", "assistant")]
    system = {"role":"system", "content":"rules"}
    current = {"role":"user", "content":"now"}
    def count(text):
        return len(text)
    calls = []
    def counted(text):
        calls.append(text)
        return count(text)
    monkeypatch.setattr(runtime,"count_tokens",counted)
    for context in (100,500,1000,2000,10000):
        groups=runtime._turn_groups(history)[-8:]
        while groups and count(json.dumps([system,*[m for group in groups for m in group],current],ensure_ascii=False)) > int(context*0.8):
            groups.pop(0)
        expected=[m for group in groups for m in group]
        calls.clear()
        assert runtime._trim_history(history,8,context,system,current)==expected
        assert len(calls) <= 18


@pytest.mark.asyncio(loop_scope="session")
async def test_b2_lock_renewal_keeps_owner_only(monkeypatch):
    from src.modules.knowledge.processing import pipeline
    async def tick(_):
        return None
    fake = SimpleNamespace(eval=AsyncMock(side_effect=asyncio.CancelledError))
    monkeypatch.setattr(pipeline.asyncio,"sleep",tick)
    with pytest.raises(asyncio.CancelledError):
        await pipeline._renew_lock(fake,"lock","owner")
    args=fake.eval.call_args.args
    assert "get" in args[0] and "expire" in args[0] and "300" in args[0]
    assert args[2:]==("lock","owner")
