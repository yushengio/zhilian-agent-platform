import asyncio
import hashlib
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select

from test.fakes import FakeMilvus


class FakeRedis:
    def __init__(self):
        self.values = {}

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return None
        self.values[key] = value
        return True

    async def delete(self, key):
        return self.values.pop(key, None) is not None

    async def exists(self, key):
        return key in self.values

    async def eval(self, _script, _num_keys, key, value):
        if self.values.get(key) == value:
            self.values.pop(key, None)
            return 1
        return 0


async def _create_kb_document(session, *, content="Project guide", dim=1024):
    from src.modules.knowledge.model import Document, KnowledgeBase

    kb = KnowledgeBase(
        name="test kb",
        embedding_model="qwen3.7-text-embedding-flash",
        embedding_dim=dim,
        indexed_embedding_model="qwen3.7-text-embedding-flash",
        indexed_embedding_dim=dim,
        chunk_size=100,
        chunk_overlap=10,
    )
    session.add(kb)
    await session.flush()
    doc = Document(
        knowledge_base_id=kb.id,
        file_name="manual.txt",
        file_type="txt",
        minio_path=f"kb/{kb.id}/manual.txt",
        status="pending",
        file_size_bytes=len(content),
    )
    session.add(doc)
    await session.flush()
    return kb, doc


@pytest.mark.asyncio(loop_scope="session")
async def test_pipeline_indexes_document_and_reuses_unchanged_embeddings(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document, KnowledgeBase, Segment
    from src.modules.knowledge.processing import pipeline
    from src.modules.usage.model import LLMUsageLog
    from src.modules.usage.service import record_usage

    fake = FakeMilvus()
    redis = FakeRedis()
    calls = 0

    async def embed(texts, *, source, usage_context, model_name, dimensions):
        nonlocal calls
        calls += len(texts)
        await record_usage(
            usage_context, kind="embedding", prompt_tokens=len(texts), status="success"
        )
        return SimpleNamespace(
            vectors=[[1.0] + [0.0] * (dimensions - 1) for _ in texts]
        )

    monkeypatch.setattr(
        pipeline,
        "download_file",
        lambda _path: b"First paragraph.\n\nSecond paragraph.",
    )
    monkeypatch.setattr(pipeline, "embed_texts", embed)
    monkeypatch.setattr(
        pipeline, "get_redis_client", lambda: asyncio.sleep(0, result=redis)
    )
    monkeypatch.setattr(
        pipeline.milvus_client, "ensure_collection", fake.ensure_collection
    )
    monkeypatch.setattr(pipeline.milvus_client, "upsert_segments", fake.upsert_segments)
    monkeypatch.setattr(
        pipeline.milvus_client, "delete_by_segment_ids", fake.delete_by_segment_ids
    )

    async with AsyncSessionLocal() as db:
        _kb, doc = await _create_kb_document(db)
        document_id = doc.id
        await db.commit()

    await pipeline.process_document(document_id)
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        kb = await db.get(KnowledgeBase, doc.knowledge_base_id)
        segments = list(
            (
                await db.scalars(
                    select(Segment).where(Segment.document_id == document_id)
                )
            ).all()
        )
        usage_count = await db.scalar(
            select(LLMUsageLog.id)
            .where(
                LLMUsageLog.source == "embedding_index",
                LLMUsageLog.document_id == document_id,
            )
            .limit(1)
        )
        assert doc.status == "completed" and doc.progress == 100
        assert doc.segment_count == 1 and kb.segment_count == 1 and kb.status == "ready"
        assert segments[0].embedding_status == "indexed"
        assert usage_count is not None
    first_calls = calls
    await pipeline.process_document(document_id)
    assert calls == first_calls


@pytest.mark.asyncio(loop_scope="session")
async def test_concurrent_processing_runs_once_and_records_chinese_failure(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document
    from src.modules.knowledge.processing import pipeline

    redis = FakeRedis()
    count = 0

    async def process(_document_id):
        nonlocal count
        count += 1
        await asyncio.sleep(0.03)

    monkeypatch.setattr(
        pipeline, "get_redis_client", lambda: asyncio.sleep(0, result=redis)
    )
    monkeypatch.setattr(pipeline, "_process_document", process)
    async with AsyncSessionLocal() as db:
        _kb, doc = await _create_kb_document(db)
        document_id = doc.id
        await db.commit()
    await asyncio.gather(
        pipeline.process_document(document_id), pipeline.process_document(document_id)
    )
    assert count == 1

    async def failing_process(_document_id):
        raise ValueError("invalid source")

    monkeypatch.setattr(pipeline, "_process_document", failing_process)
    await pipeline.process_document(document_id)
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        assert doc.status == "failed"
        assert len(doc.error_message) <= 500
        assert "\u6587\u6863\u5904\u7406\u5931\u8d25" in doc.error_message


@pytest.mark.asyncio(loop_scope="session")
async def test_embedding_failure_can_retry_without_losing_document(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document
    from src.modules.knowledge.processing import pipeline

    fake = FakeMilvus()
    redis = FakeRedis()
    attempts = 0

    async def embed(texts, *, source, usage_context, model_name, dimensions):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ValueError("embedding service unavailable")
        return SimpleNamespace(
            vectors=[[1.0] + [0.0] * (dimensions - 1) for _ in texts]
        )

    monkeypatch.setattr(pipeline, "download_file", lambda _path: b"Retry content.")
    monkeypatch.setattr(pipeline, "embed_texts", embed)
    monkeypatch.setattr(
        pipeline, "get_redis_client", lambda: asyncio.sleep(0, result=redis)
    )
    monkeypatch.setattr(
        pipeline.milvus_client, "ensure_collection", fake.ensure_collection
    )
    monkeypatch.setattr(pipeline.milvus_client, "upsert_segments", fake.upsert_segments)
    monkeypatch.setattr(
        pipeline.milvus_client, "delete_by_segment_ids", fake.delete_by_segment_ids
    )
    async with AsyncSessionLocal() as db:
        _kb, doc = await _create_kb_document(db)
        document_id = doc.id
        await db.commit()
    await pipeline.process_document(document_id)
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        assert (
            doc.status == "failed"
            and "\u6587\u6863\u5904\u7406\u5931\u8d25" in doc.error_message
        )
    await pipeline.process_document(document_id)
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        assert doc.status == "completed"
    assert attempts == 2


@pytest.mark.asyncio(loop_scope="session")
async def test_retrieval_strategies_filter_normalize_and_use_mysql_content(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document, KnowledgeBase, Segment
    from src.modules.knowledge.retrieval import retrieve

    fake = FakeMilvus()
    embedding_calls = 0

    async def fake_embed(texts, *, source, usage_context, model_name, dimensions):
        nonlocal embedding_calls
        embedding_calls += len(texts)
        return SimpleNamespace(
            vectors=[[1.0] + [0.0] * (dimensions - 1) for _ in texts]
        )

    monkeypatch.setattr("src.modules.knowledge.retrieval.embed_texts", fake_embed)
    monkeypatch.setattr(
        "src.modules.knowledge.retrieval.milvus_client.search_dense", fake.search_dense
    )
    monkeypatch.setattr(
        "src.modules.knowledge.retrieval.milvus_client.search_sparse",
        fake.search_sparse,
    )

    async with AsyncSessionLocal() as db:
        kbs = [
            KnowledgeBase(
                name="KB 1", embedding_dim=2, chunk_size=100, chunk_overlap=0
            ),
            KnowledgeBase(
                name="KB 2", embedding_dim=3, chunk_size=100, chunk_overlap=0
            ),
        ]
        db.add_all(kbs)
        await db.flush()
        docs = [
            Document(
                knowledge_base_id=kb.id,
                file_name=f"doc-{index}.txt",
                file_type="txt",
                status="completed",
            )
            for index, kb in enumerate(kbs)
        ]
        db.add_all(docs)
        await db.flush()
        segments = [
            Segment(
                knowledge_base_id=kbs[0].id,
                document_id=docs[0].id,
                position=0,
                content="mysql authoritative text",
                content_hash="a",
                embedding_status="indexed",
            ),
            Segment(
                knowledge_base_id=kbs[1].id,
                document_id=docs[1].id,
                position=0,
                content="second knowledge text",
                content_hash="b",
                embedding_status="indexed",
            ),
        ]
        db.add_all(segments)
        await db.flush()
        await db.commit()
        await fake.ensure_collection(kbs[0].id, 2)
        await fake.ensure_collection(kbs[1].id, 2)
        await fake.upsert_segments(
            kbs[0].id,
            [
                {
                    "segment_id": segments[0].id,
                    "document_id": docs[0].id,
                    "content": "stale milvus text",
                    "dense": [1.0, 0.0],
                }
            ],
        )
        await fake.upsert_segments(
            kbs[0].id,
            [
                {
                    "segment_id": 999999,
                    "document_id": docs[0].id,
                    "content": "orphan vector",
                    "dense": [1.0, 0.0],
                }
            ],
        )
        await fake.upsert_segments(
            kbs[1].id,
            [
                {
                    "segment_id": segments[1].id,
                    "document_id": docs[1].id,
                    "content": "second knowledge text",
                    "dense": [0.0, 1.0],
                }
            ],
        )

        vector = await retrieve(
            db,
            [kb.id for kb in kbs],
            "knowledge",
            strategy="vector",
            top_k=5,
            similarity_threshold=0.8,
            usage_ctx=None,
            count_hits=True,
        )
        assert embedding_calls == 1
        assert len(vector) == 1
        assert vector[0].content == "mysql authoritative text"
        assert vector[0].segment_id == segments[0].id
        assert (
            await db.scalar(
                select(Segment.hit_count).where(Segment.id == segments[0].id)
            )
            == 1
        )
        fulltext = await retrieve(
            db,
            [kbs[1].id],
            "second",
            strategy="fulltext",
            top_k=5,
            similarity_threshold=1.0,
            usage_ctx=None,
        )
        assert len(fulltext) == 1 and 0 <= fulltext[0].score <= 1
        hybrid = await retrieve(
            db,
            [kb.id for kb in kbs],
            "knowledge",
            strategy="hybrid",
            top_k=5,
            similarity_threshold=0.8,
            usage_ctx=None,
        )
        assert hybrid and all(0 <= chunk.score <= 1 for chunk in hybrid)


@pytest.mark.asyncio(loop_scope="session")
async def test_completed_duplicate_upload_is_rejected_before_minio(monkeypatch):
    from src.core.exceptions import BizException
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document
    from src.modules.knowledge.service import KnowledgeService

    content = b"same file"
    async with AsyncSessionLocal() as db:
        from src.modules.knowledge.model import KnowledgeBase

        kb = KnowledgeBase(name="dedupe kb")
        db.add(kb)
        await db.flush()
        db.add(
            Document(
                knowledge_base_id=kb.id,
                file_name="original.md",
                file_type="md",
                status="completed",
                content_hash=hashlib.sha256(content).hexdigest(),
            )
        )
        await db.commit()
        service = KnowledgeService(db)
        monkeypatch.setattr(
            "src.modules.knowledge.service.upload_file",
            lambda *_args, **_kwargs: pytest.fail("duplicate upload reached MinIO"),
        )
        with pytest.raises(BizException) as exc_info:
            await service.upload_document(
                kb.id,
                "copy.md",
                "text/markdown",
                content,
                background_tasks=BackgroundTasks(),
            )
        assert (
            "\u8be5\u6587\u4ef6\u5df2\u5b58\u5728\u4e8e\u672c\u77e5\u8bc6\u5e93"
            in exc_info.value.message
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_reindex_drops_changed_vector_collection_and_schedules_documents(
    monkeypatch,
):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Segment
    from src.modules.knowledge.service import KnowledgeService

    scheduled_drop = []
    scheduled_documents = []

    async def drop_collection(kb_id, *, strict=False):
        assert strict
        scheduled_drop.append(kb_id)

    async def process_document(document_id, *, only_pending=False):
        assert only_pending
        scheduled_documents.append(document_id)

    monkeypatch.setattr(
        KnowledgeService, "_drop_milvus_collection", staticmethod(drop_collection)
    )
    monkeypatch.setattr(
        "src.modules.knowledge.service.process_document", process_document
    )
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db, dim=512)
        kb.indexed_embedding_dim = 1024
        segment = Segment(
            knowledge_base_id=kb.id,
            document_id=doc.id,
            position=0,
            content="existing",
            content_hash="hash",
            embedding_status="indexed",
        )
        db.add(segment)
        await db.flush()
        background_tasks = BackgroundTasks()
        result = await KnowledgeService(db).reindex(kb.id, background_tasks)
        assert result == {"documents": 1}
        assert doc.status == "pending" and kb.index_version == 1
        assert segment.embedding_status == "pending"
        assert scheduled_drop == [kb.id]
        assert len(background_tasks.tasks) == 1
        await db.commit()
        for task in background_tasks.tasks:
            await task.func(*task.args, **task.kwargs)
        assert scheduled_drop == [kb.id]
        assert scheduled_documents == [doc.id]


@pytest.mark.asyncio(loop_scope="session")
async def test_upload_background_task_observes_committed_document(client, monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document, KnowledgeBase
    from test.test_contract_consistency import contract_admin_headers

    async with AsyncSessionLocal() as db:
        kb = KnowledgeBase(name="background upload kb")
        db.add(kb)
        await db.commit()
        kb_id = kb.id
    observed = []
    monkeypatch.setattr(
        "src.modules.knowledge.service.upload_file",
        lambda object_name, *_args, **_kwargs: object_name,
    )

    async def inspect_committed_document(document_id, *, only_pending=False):
        assert only_pending
        async with AsyncSessionLocal() as db:
            observed.append(await db.get(Document, document_id) is not None)

    monkeypatch.setattr(
        "src.modules.knowledge.service.process_document", inspect_committed_document
    )
    response = await client.post(
        f"/api/v1/knowledge-bases/{kb_id}/documents",
        headers=await contract_admin_headers(),
        files={"file": ("guide.md", b"# guide", "text/markdown")},
    )
    assert response.status_code == 200
    assert observed == [True]


@pytest.mark.asyncio(loop_scope="session")
async def test_startup_recovery_schedules_abandoned_processing_without_reset(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document
    from src.modules.knowledge.processing import pipeline

    redis = FakeRedis()
    scheduled = []

    async def process(document_id, *, only_pending=False):
        assert only_pending
        scheduled.append(document_id)

    monkeypatch.setattr(
        pipeline, "get_redis_client", lambda: asyncio.sleep(0, result=redis)
    )
    monkeypatch.setattr(pipeline, "process_document", process)
    async with AsyncSessionLocal() as db:
        _kb, doc = await _create_kb_document(db)
        doc.status = "processing"
        doc.progress = 55
        document_id = doc.id
        await db.commit()
    assert await pipeline.recover_pending_documents() == 1
    await asyncio.sleep(0)
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        assert doc.status == "processing" and doc.progress == 55
    assert scheduled == [document_id]


@pytest.mark.asyncio(loop_scope="session")
async def test_edit_and_delete_segment_keep_fake_milvus_in_sync(monkeypatch):
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Segment
    from src.modules.knowledge.schema import SegmentUpdate
    from src.modules.knowledge.service import KnowledgeService

    fake = FakeMilvus()

    async def embed(texts, *, source, usage_context, model_name, dimensions):
        return SimpleNamespace(vectors=[[1.0] + [0.0] * (dimensions - 1)])

    monkeypatch.setattr("src.modules.knowledge.service.embed_texts", embed)
    monkeypatch.setattr(
        "src.modules.knowledge.service.milvus_client.ensure_collection",
        fake.ensure_collection,
    )
    monkeypatch.setattr(
        "src.modules.knowledge.service.milvus_client.upsert_segments",
        fake.upsert_segments,
    )
    monkeypatch.setattr(
        KnowledgeService, "_delete_milvus_segments", fake.delete_by_segment_ids
    )
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db)
        segment = Segment(
            knowledge_base_id=kb.id,
            document_id=doc.id,
            position=0,
            content="before",
            content_hash="old",
            embedding_status="pending",
        )
        db.add(segment)
        await db.flush()
        service = KnowledgeService(db)
        updated = await service.update_segment(
            kb.id, segment.id, SegmentUpdate(content="after")
        )
        assert updated.content == "after" and updated.embedding_status == "indexed"
        assert fake.collections[kb.id][segment.id]["content"] == "after"
        background_tasks = BackgroundTasks()
        await service.delete_segment(kb.id, segment.id, background_tasks)
        await db.commit()
        for task in background_tasks.tasks:
            await task.func(*task.args, **task.kwargs)
        await db.commit()
        assert segment.id not in fake.collections[kb.id]


@pytest.mark.asyncio(loop_scope="session")
async def test_knowledge_status_reflects_document_state_combinations():
    from src.infra.database import AsyncSessionLocal
    from src.modules.knowledge.model import Document
    from src.modules.knowledge.processing.pipeline import _refresh_knowledge_status

    async with AsyncSessionLocal() as db:
        kb, _doc = await _create_kb_document(db)
        await db.delete(_doc)
        await db.flush()
        assert await _refresh_knowledge_status(db, kb.id) == "empty"
        pending = Document(
            knowledge_base_id=kb.id,
            file_name="pending",
            file_type="txt",
            status="pending",
        )
        db.add(pending)
        await db.flush()
        assert await _refresh_knowledge_status(db, kb.id) == "indexing"
        pending.status = "failed"
        await db.flush()
        assert await _refresh_knowledge_status(db, kb.id) == "error"
        completed = Document(
            knowledge_base_id=kb.id,
            file_name="complete",
            file_type="txt",
            status="completed",
        )
        db.add(completed)
        await db.flush()
        assert await _refresh_knowledge_status(db, kb.id) == "ready"
