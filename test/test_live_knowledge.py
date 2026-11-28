import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from src.infra import milvus_client


@pytest.mark.live
@pytest.mark.asyncio(loop_scope="session")
async def test_live_milvus_bm25_dense_hybrid_and_cleanup():
    kb_id = int(uuid.uuid4().int % 900_000_000) + 10_000_000
    rows = [
        {
            "segment_id": 910001,
            "document_id": 920001,
            "content": "\u8fb0\u5149\u5e73\u53f0\u7528\u6237\u4f7f\u7528\u624b\u518c",
            "dense": [1.0, 0.0, 0.0],
        },
        {
            "segment_id": 910002,
            "document_id": 920001,
            "content": "\u5411\u91cf\u68c0\u7d22\u548c\u5168\u6587\u641c\u7d22\u8bf4\u660e",
            "dense": [0.0, 1.0, 0.0],
        },
        {
            "segment_id": 910003,
            "document_id": 920001,
            "content": "Agent \u5de5\u5177\u8c03\u7528\u6d41\u7a0b",
            "dense": [0.0, 0.0, 1.0],
        },
    ]
    try:
        await milvus_client.ensure_collection(kb_id, 3)
        await milvus_client.upsert_segments(kb_id, rows)
        await asyncio.sleep(1)
        dense = await milvus_client.search_dense(kb_id, [1.0, 0.0, 0.0], 3)
        sparse = await milvus_client.search_sparse(kb_id, "\u5e73\u53f0\u7528\u6237", 3)
        hybrid = await milvus_client.search_hybrid(
            kb_id, [1.0, 0.0, 0.0], "\u5e73\u53f0\u7528\u6237", 3
        )
        assert dense and dense[0]["segment_id"] == 910001
        assert sparse and hybrid
        await milvus_client.delete_by_segment_ids(kb_id, [910003])
        await milvus_client.delete_by_document(kb_id, 920001)
    finally:
        await milvus_client.drop_collection(kb_id)


@pytest.mark.live
@pytest.mark.asyncio(loop_scope="session")
async def test_live_upload_embedding_pipeline_and_retrieval():
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal
    from src.infra.minio_client import delete_object, ensure_bucket_exists
    from src.modules.knowledge.model import Document, KnowledgeBase
    from src.modules.knowledge.processing.pipeline import process_document
    from src.modules.knowledge.retrieval import retrieve
    from src.modules.knowledge.schema import KnowledgeBaseCreate
    from src.modules.knowledge.service import KnowledgeService
    from src.modules.usage.model import LLMUsageLog
    from src.modules.usage.service import UsageContext

    settings = get_settings()
    await asyncio.to_thread(ensure_bucket_exists)
    async with AsyncSessionLocal() as db:
        kb_read = await KnowledgeService(db).create_kb(
            KnowledgeBaseCreate(
                name=f"live-rag-{uuid.uuid4().hex[:8]}",
                embedding_model=settings.EMBEDDING_MODEL,
                chunk_size=500,
                chunk_overlap=50,
            )
        )
        await db.commit()
        kb_id = kb_read.id
    document_id = None
    minio_path = None
    try:
        content = (
            "The sunflower handbook explains vector indexing, retrieval, and Chinese knowledge search. "
            * 4
        ).encode("utf-8")
        async with AsyncSessionLocal() as db:
            uploaded = await KnowledgeService(db).upload_document(
                kb_id=kb_id,
                file_name="live-rag.txt",
                file_type="text/plain",
                file_bytes=content,
                current_user="live-test",
            )
            document_id = uploaded.id
            minio_path = uploaded.minio_path
            await db.commit()
        await process_document(document_id)
        async with AsyncSessionLocal() as db:
            document = await db.get(Document, document_id)
            assert document.status == "completed" and document.segment_count > 0
            chunks = await retrieve(
                db,
                [kb_id],
                "sunflower retrieval handbook",
                strategy="hybrid",
                top_k=3,
                similarity_threshold=0.0,
                usage_ctx=UsageContext(source="embedding_query"),
            )
            assert chunks
            usage = await db.scalar(
                select(func.coalesce(func.sum(LLMUsageLog.total_tokens), 0)).where(
                    LLMUsageLog.knowledge_base_id == kb_id,
                )
            )
            assert 0 < usage < 500
            print(f"Live knowledge embedding and query tokens: {usage}")
    finally:
        async with AsyncSessionLocal() as db:
            kb = await db.get(KnowledgeBase, kb_id)
            if kb is not None:
                await db.delete(kb)
                await db.commit()
        await milvus_client.drop_collection(kb_id)
        if minio_path:
            await asyncio.to_thread(delete_object, minio_path)
