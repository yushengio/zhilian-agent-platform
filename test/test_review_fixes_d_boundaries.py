"""知识库外部索引、数据库读视图与任务租约的边界回归。"""

import asyncio
import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.infra.redis_cache import _redis_client as redis
from src.modules.knowledge.model import Document, Segment
from src.modules.knowledge.schema import SegmentUpdate
from src.modules.knowledge.service import KnowledgeService
from test.fakes import FakeMilvus
from test.test_knowledge_rag import _create_kb_document

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _indexed_segment():
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db, dim=4)
        doc.status = "completed"
        segment = Segment(
            knowledge_base_id=kb.id,
            document_id=doc.id,
            position=0,
            content="old",
            content_hash=hashlib.sha256(b"old").hexdigest(),
            embedding_status="indexed",
        )
        db.add(segment)
        await db.commit()
        return kb.id, doc.id, segment.id


async def _install_index(monkeypatch, kid, did, sid):
    fake = FakeMilvus()
    await fake.upsert_segments(
        kid,
        [
            {
                "segment_id": sid,
                "document_id": did,
                "content": "old",
                "dense": [1, 0, 0, 0],
            }
        ],
    )
    embed = AsyncMock(return_value=SimpleNamespace(vectors=[[1, 0, 0, 0]]))
    monkeypatch.setattr("src.modules.knowledge.service.embed_texts", embed)
    monkeypatch.setattr("src.modules.knowledge.retrieval.embed_texts", embed)
    monkeypatch.setattr(
        "src.infra.milvus_client.ensure_collection", fake.ensure_collection
    )
    monkeypatch.setattr("src.infra.milvus_client.upsert_segments", fake.upsert_segments)
    monkeypatch.setattr("src.infra.milvus_client.search_dense", fake.search_dense)
    return fake


async def _retrieve_and_commit(db, kid):
    from src.modules.knowledge.retrieval import retrieve

    chunks = await retrieve(
        db,
        [kid],
        "q",
        strategy="vector",
        top_k=5,
        similarity_threshold=0,
        usage_ctx=None,
    )
    await db.commit()
    return chunks


async def test_old_rr_view_cannot_pair_new_vector_with_old_indexed_body(monkeypatch):
    kid, did, sid = await _indexed_segment()
    fake = await _install_index(monkeypatch, kid, did, sid)
    wrote, release = asyncio.Event(), asyncio.Event()

    async def paused_upsert(kb_id, rows):
        await fake.upsert_segments(kb_id, rows)
        wrote.set()
        await release.wait()

    monkeypatch.setattr("src.infra.milvus_client.upsert_segments", paused_upsert)

    async def edit():
        async with AsyncSessionLocal() as db:
            return await KnowledgeService(db).update_segment(
                kid, sid, SegmentUpdate(content="new")
            )

    async with AsyncSessionLocal() as reader:
        # 提前建立与索引查询不同步的 RR 一致性读视图。
        assert (
            await reader.scalar(select(Segment.content).where(Segment.id == sid))
            == "old"
        )
        editor = asyncio.create_task(edit())
        read_task = None
        try:
            await asyncio.wait_for(wrote.wait(), 5)
            read_task = asyncio.create_task(_retrieve_and_commit(reader, kid))
            await asyncio.wait({read_task}, timeout=0.1)
            release.set()
            chunks = await asyncio.wait_for(read_task, 5)
            await asyncio.wait_for(editor, 5)
        finally:
            release.set()
            for task in (read_task, editor):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(
                *(task for task in (read_task, editor) if task is not None),
                return_exceptions=True,
            )
    # 可以暂时隐藏 pending，也可以等编辑完成；不得把新向量解释成旧正文。
    assert all(chunk.content == "new" for chunk in chunks)


async def test_search_snapshot_and_sql_body_stay_paired_when_editor_waits(monkeypatch):
    kid, did, sid = await _indexed_segment()
    fake = await _install_index(monkeypatch, kid, did, sid)
    searched, release_search = asyncio.Event(), asyncio.Event()
    edited = asyncio.Event()
    embedding_started = asyncio.Event()

    async def embed_edit(*args, **kwargs):
        embedding_started.set()
        return SimpleNamespace(vectors=[[1, 0, 0, 0]])

    monkeypatch.setattr("src.modules.knowledge.service.embed_texts", embed_edit)

    async def paused_search(*args):
        hits = await fake.search_dense(*args)
        searched.set()
        await release_search.wait()
        return hits

    async def edit():
        async with AsyncSessionLocal() as db:
            await KnowledgeService(db).update_segment(
                kid, sid, SegmentUpdate(content="new")
            )
        edited.set()

    monkeypatch.setattr("src.infra.milvus_client.search_dense", paused_search)
    async with AsyncSessionLocal() as reader:
        # READ COMMITTED 暴露“旧向量命中 + 最新正文”的相反方向竞态。
        await reader.connection(execution_options={"isolation_level": "READ COMMITTED"})
        read_task = asyncio.create_task(_retrieve_and_commit(reader, kid))
        editor = None
        try:
            await asyncio.wait_for(searched.wait(), 5)
            editor = asyncio.create_task(edit())
            await asyncio.wait({editor}, timeout=0.1)
            editor_finished_before_reader = edited.is_set()
            embedding_started_before_reader = embedding_started.is_set()
            release_search.set()
            chunks = await asyncio.wait_for(read_task, 5)
            await asyncio.wait_for(editor, 5)
        finally:
            release_search.set()
            for task in (read_task, editor):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(
                *(task for task in (read_task, editor) if task is not None),
                return_exceptions=True,
            )
    assert not editor_finished_before_reader
    assert not embedding_started_before_reader
    assert [chunk.content for chunk in chunks] == ["old"]


@pytest.mark.parametrize("operation", ["delete_kb", "reindex"])
async def test_management_old_view_includes_documents_committed_after_snapshot(
    monkeypatch, operation
):
    async with AsyncSessionLocal() as db:
        kb, old_doc = await _create_kb_document(db)
        old_doc.status = "completed"
        await db.commit()
        kid, old_id, old_path = kb.id, old_doc.id, old_doc.minio_path
    process = AsyncMock()
    cleanup = AsyncMock()
    monkeypatch.setattr("src.modules.knowledge.service.process_document", process)
    monkeypatch.setattr(KnowledgeService, "_drop_milvus_collection", AsyncMock())
    monkeypatch.setattr(KnowledgeService, "_delete_minio_objects", cleanup)
    async with AsyncSessionLocal() as reader:
        assert (
            await reader.scalar(select(Document.id).where(Document.id == old_id))
            == old_id
        )
        async with AsyncSessionLocal() as writer:
            doc = Document(
                knowledge_base_id=kid,
                file_name="late.txt",
                file_type="txt",
                status="completed",
                minio_path=f"kb/{kid}/late.txt",
            )
            writer.add(doc)
            await writer.commit()
            new_id, new_path = doc.id, doc.minio_path
        tasks = BackgroundTasks()
        await getattr(KnowledgeService(reader), operation)(kid, tasks)
        await tasks()
    if operation == "reindex":
        assert {call.args[0] for call in process.await_args_list} == {old_id, new_id}
    else:
        assert {path for call in cleanup.await_args_list for path in call.args[0]} == {
            old_path,
            new_path,
        }


@pytest.mark.parametrize("operation", ["retry", "reindex", "upload"])
async def test_delayed_background_task_does_not_reprocess_completed_document(
    monkeypatch, operation
):
    from src.modules.knowledge.processing import pipeline

    process = AsyncMock()
    monkeypatch.setattr(pipeline, "_process_document", process)
    monkeypatch.setattr(
        "src.modules.knowledge.service.upload_file", lambda *args, **kwargs: None
    )
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db)
        doc.status = "failed"
        await db.commit()
        kid, did = kb.id, doc.id
        tasks = BackgroundTasks()
        service = KnowledgeService(db)
        if operation == "retry":
            await service.retry_document(kid, did, tasks)
        elif operation == "reindex":
            await service.reindex(kid, tasks)
        else:
            uploaded = await service.upload_document(
                kid, "new.txt", "text/plain", b"new upload", background_tasks=tasks
            )
            did = uploaded.id
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, did)
        doc.status = "completed"
        db.add(
            Segment(
                knowledge_base_id=kid,
                document_id=did,
                position=0,
                content="edited after recovery",
                embedding_status="indexed",
            )
        )
        await db.commit()
    await asyncio.wait_for(tasks(), 5)
    # 原响应任务延迟执行时，恢复任务和后续编辑已经完成。
    process.assert_not_awaited()
    async with AsyncSessionLocal() as db:
        assert (
            await db.scalar(select(Segment.content).where(Segment.document_id == did))
            == "edited after recovery"
        )


async def test_successful_external_upsert_then_commit_failure_keeps_segment_pending(
    monkeypatch,
):
    kid, did, sid = await _indexed_segment()
    fake = await _install_index(monkeypatch, kid, did, sid)
    wrote = False

    async def upsert(*args):
        nonlocal wrote
        await fake.upsert_segments(*args)
        wrote = True

    monkeypatch.setattr("src.infra.milvus_client.upsert_segments", upsert)
    async with AsyncSessionLocal() as db:
        commit = db.commit

        async def fail_final_commit():
            if wrote:
                raise RuntimeError("synthetic final SQL commit failure")
            await commit()

        monkeypatch.setattr(db, "commit", fail_final_commit)
        with pytest.raises(RuntimeError, match="synthetic final SQL commit failure"):
            await KnowledgeService(db).update_segment(
                kid, sid, SegmentUpdate(content="new")
            )
    async with AsyncSessionLocal() as db:
        seg = await db.get(Segment, sid)
        assert seg.content == "old" and seg.embedding_status == "pending"
        assert await _retrieve_and_commit(db, kid) == []
    assert fake.collections[kid][sid]["content"] == "new"
    assert not await redis.exists(f"kb:doc:{did}:lock")


@pytest.mark.parametrize("failure", ["lost_owner", "redis_unavailable"])
async def test_lease_renewal_failure_cancels_holder_before_more_work(
    monkeypatch, failure
):
    from src.modules.knowledge.processing.pipeline import _renew_lock

    key = "kb:doc:review-renewal:lock"
    await redis.set(key, "owner", ex=300)
    holder_wait = asyncio.Event()
    wrote = False

    async def hold():
        nonlocal wrote
        await holder_wait.wait()
        wrote = True

    holder = asyncio.create_task(hold())
    renewal = None
    try:
        if failure == "lost_owner":
            await redis.set(key, "replacement", ex=300)
        else:
            monkeypatch.setattr(
                redis,
                "eval",
                AsyncMock(side_effect=ConnectionError("synthetic Redis failure")),
            )
        renewal = asyncio.create_task(
            _renew_lock(redis, key, "owner", holder=holder, interval=0.01)
        )
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(holder, 1)
        assert holder.cancelled() and not wrote
        if failure == "lost_owner":
            assert await redis.get(key) == "replacement"
    finally:
        holder.cancel()
        if renewal is not None:
            renewal.cancel()
        await asyncio.gather(
            *(task for task in (holder, renewal) if task is not None),
            return_exceptions=True,
        )
        await redis.delete(key)


@pytest.mark.parametrize("channel", ["dense", "sparse", "hybrid"])
async def test_vector_search_requests_strong_visibility(monkeypatch, channel):
    from src.infra import milvus_client

    calls = []

    class Client:
        def has_collection(self, _name):
            return True

        def search(self, **kwargs):
            calls.append(kwargs)
            return [[]]

        def hybrid_search(self, **kwargs):
            calls.append(kwargs)
            return [[]]

    monkeypatch.setattr(milvus_client, "_get_client", lambda: Client())
    if channel == "dense":
        milvus_client._search_dense(1, [1, 0, 0, 0], 3)
    elif channel == "sparse":
        milvus_client._search_sparse(1, "q", 3)
    else:
        milvus_client._search_hybrid(1, [1, 0, 0, 0], "q", 3)
    assert calls[0].get("consistency_level") == "Strong"
