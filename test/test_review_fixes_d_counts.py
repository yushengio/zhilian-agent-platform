"""知识库删除与并发处理结束后的状态、计数必须反映已提交事实。"""

import asyncio
import hashlib
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import func, select

from src.infra.database import AsyncSessionLocal
from src.modules.knowledge.model import Document, KnowledgeBase, Segment
from src.modules.knowledge.service import KnowledgeService
from test.fakes import FakeMilvus
from test.test_knowledge_rag import _create_kb_document

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_delete_document_with_old_view_preserves_late_document_counts_and_status():
    async with AsyncSessionLocal() as db:
        kb, old_doc = await _create_kb_document(db)
        old_doc.status = "completed"
        kb.document_count = kb.segment_count = 1
        kb.status = "ready"
        db.add(
            Segment(
                knowledge_base_id=kb.id,
                document_id=old_doc.id,
                position=0,
                content="old",
                embedding_status="indexed",
            )
        )
        await db.commit()
        kid, old_id = kb.id, old_doc.id
    async with AsyncSessionLocal() as reader:
        assert (
            await reader.scalar(select(Document.id).where(Document.id == old_id))
            == old_id
        )
        async with AsyncSessionLocal() as writer:
            kb = await writer.get(KnowledgeBase, kid)
            late = Document(
                knowledge_base_id=kid,
                file_name="late.txt",
                file_type="txt",
                status="failed",
                minio_path=f"kb/{kid}/late.txt",
            )
            writer.add(late)
            await writer.flush()
            writer.add(
                Segment(
                    knowledge_base_id=kid,
                    document_id=late.id,
                    position=0,
                    content="late",
                    embedding_status="failed",
                )
            )
            kb.document_count = kb.segment_count = 2
            kb.status = "ready"
            await writer.commit()
        # 不运行外部删除后台任务；本例只验收已提交的数据库状态和计数。
        await KnowledgeService(reader).delete_document(kid, old_id, BackgroundTasks())
    async with AsyncSessionLocal() as db:
        kb = await db.get(KnowledgeBase, kid)
        assert kb.document_count == 1
        assert kb.segment_count == 1
        assert kb.status == "error"
        assert (
            await db.scalar(
                select(func.count(Segment.id)).where(Segment.knowledge_base_id == kid)
            )
            == 1
        )


async def test_worker_finishing_last_cannot_overwrite_newer_counts_with_old_view(
    monkeypatch,
):
    from src.modules.knowledge.processing import pipeline

    first_at_final = threading.Event()
    release_first = threading.Event()
    fake = FakeMilvus()
    async with AsyncSessionLocal() as db:
        kb, first = await _create_kb_document(db, dim=4)
        second = Document(
            knowledge_base_id=kb.id,
            file_name="second.txt",
            file_type="txt",
            minio_path=f"kb/{kb.id}/second.txt",
            status="pending",
        )
        db.add(second)
        await db.flush()
        segment = Segment(
            knowledge_base_id=kb.id,
            document_id=first.id,
            position=0,
            content="first",
            content_hash=hashlib.sha256(b"first").hexdigest(),
            embedding_status="indexed",
        )
        db.add(segment)
        kb.document_count, kb.segment_count = 2, 1
        kb.status = "indexing"
        await db.commit()
        kid, first_id, second_id, sid = kb.id, first.id, second.id, segment.id
    await fake.upsert_segments(
        kid,
        [
            {
                "segment_id": sid,
                "document_id": first_id,
                "content": "first",
                "dense": [1, 0, 0, 0],
            }
        ],
    )

    def count_tokens(text):
        # 第一份文档复用已有索引，因此这一处只会在其最终汇总时调用。
        if text == "first":
            first_at_final.set()
            if not release_first.wait(5):
                raise RuntimeError("synthetic finalization barrier timed out")
        return len(text)

    monkeypatch.setattr(pipeline, "count_tokens", count_tokens)
    monkeypatch.setattr(
        pipeline,
        "download_file",
        lambda path: b"second" if path.endswith("second.txt") else b"first",
    )
    monkeypatch.setattr(
        pipeline,
        "embed_texts",
        AsyncMock(return_value=SimpleNamespace(vectors=[[1, 0, 0, 0]])),
    )
    for name in ("ensure_collection", "upsert_segments", "delete_by_segment_ids"):
        monkeypatch.setattr(pipeline.milvus_client, name, getattr(fake, name))
    first_task = asyncio.create_task(pipeline.process_document(first_id))
    second_task = None
    try:
        assert await asyncio.wait_for(asyncio.to_thread(first_at_final.wait, 5), 6)
        second_task = asyncio.create_task(pipeline.process_document(second_id))
        # 正确实现可以先锁知识库而使第二任务等待；旧实现会先完成第二任务，
        # 随后第一任务用旧读视图覆盖第二任务刚写入的汇总。
        await asyncio.wait({second_task}, timeout=1)
        release_first.set()
        await asyncio.wait_for(asyncio.gather(first_task, second_task), 10)
    finally:
        release_first.set()
        for task in (first_task, second_task):
            if task is not None and not task.done():
                task.cancel()
        await asyncio.gather(
            *(task for task in (first_task, second_task) if task is not None),
            return_exceptions=True,
        )
    async with AsyncSessionLocal() as db:
        docs = list(
            (
                await db.scalars(
                    select(Document).where(Document.knowledge_base_id == kid)
                )
            ).all()
        )
        kb = await db.get(KnowledgeBase, kid)
        actual_segments = await db.scalar(
            select(func.count(Segment.id)).where(Segment.knowledge_base_id == kid)
        )
        assert {doc.status for doc in docs} == {"completed"}
        assert actual_segments == 2
        assert kb.segment_count == actual_segments
        assert kb.status == "ready"
