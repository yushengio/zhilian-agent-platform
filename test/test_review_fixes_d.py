"""知识库处理与管理操作的交错和失败恢复。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks

from src.core.exceptions import BizException
from src.infra.database import AsyncSessionLocal
from src.infra.redis_cache import _redis_client
from src.modules.knowledge.model import Document, Segment
from src.modules.knowledge.schema import SegmentUpdate
from src.modules.knowledge.service import KnowledgeService
from test.fakes import FakeMilvus
from test.test_knowledge_rag import _create_kb_document

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize("operation", ["delete_document", "reindex", "delete_kb"])
async def test_management_does_not_mutate_documents_while_worker_holds_lease(operation):
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db)
        doc.status = "processing"
        await db.commit()
        did = doc.id
        key = f"kb:doc:{doc.id}:lock"
        await _redis_client.set(key, "active-worker", ex=300)
        try:
            svc = KnowledgeService(db)
            args = (
                (kb.id, doc.id, BackgroundTasks())
                if operation == "delete_document"
                else (kb.id, BackgroundTasks())
            )
            with pytest.raises(BizException):
                await getattr(svc, operation)(*args)
            assert await db.get(Document, did) is not None
            assert await _redis_client.get(key) == "active-worker"
        finally:
            await _redis_client.delete(key)


async def test_reindex_failure_does_not_claim_new_index_configuration(monkeypatch):
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db, dim=512)
        kb.indexed_embedding_dim = 1024
        await db.commit()
        monkeypatch.setattr(
            "src.infra.milvus_client.drop_collection",
            AsyncMock(side_effect=RuntimeError("synthetic storage failure")),
        )
        monkeypatch.setattr(
            "src.modules.knowledge.service.process_document", AsyncMock()
        )
        tasks = BackgroundTasks()
        try:
            await KnowledgeService(db).reindex(kb.id, tasks)
            await tasks()
        except BizException:
            pass
        assert kb.indexed_embedding_dim == 1024
        assert doc.status != "completed"


async def test_segment_is_hidden_during_external_index_update(monkeypatch):
    from src.modules.knowledge.retrieval import retrieve

    fake = FakeMilvus()
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db, dim=4)
        doc.status = "completed"
        segment = Segment(
            knowledge_base_id=kb.id,
            document_id=doc.id,
            position=0,
            content="old",
            embedding_status="indexed",
        )
        db.add(segment)
        await db.commit()
        kid, sid = kb.id, segment.id
        await fake.upsert_segments(
            kid,
            [
                {
                    "segment_id": sid,
                    "document_id": doc.id,
                    "content": "old",
                    "dense": [1, 0, 0, 0],
                }
            ],
        )
    entered, release = asyncio.Event(), asyncio.Event()

    async def upsert(kid, rows):
        await fake.upsert_segments(kid, rows)
        entered.set()
        await release.wait()

    embed = AsyncMock(return_value=SimpleNamespace(vectors=[[1, 0, 0, 0]]))
    monkeypatch.setattr("src.modules.knowledge.service.embed_texts", embed)
    monkeypatch.setattr("src.modules.knowledge.retrieval.embed_texts", embed)
    monkeypatch.setattr(
        "src.infra.milvus_client.ensure_collection", fake.ensure_collection
    )
    monkeypatch.setattr("src.infra.milvus_client.upsert_segments", upsert)
    monkeypatch.setattr("src.infra.milvus_client.search_dense", fake.search_dense)

    async def edit():
        async with AsyncSessionLocal() as db:
            result = await KnowledgeService(db).update_segment(
                kid, sid, SegmentUpdate(content="new")
            )
            await db.commit()
            return result

    task = asyncio.create_task(edit())
    try:
        await asyncio.wait_for(entered.wait(), 5)
        async with AsyncSessionLocal() as db:
            chunks = await retrieve(
                db,
                [kid],
                "q",
                strategy="vector",
                top_k=5,
                similarity_threshold=0,
                usage_ctx=None,
            )
            assert chunks == []
    finally:
        release.set()
        result = await task
    assert result.embedding_status == "indexed" and result.content == "new"
