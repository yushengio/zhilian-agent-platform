"""重建完成后已有RR快照的请求必须使用当前向量配置。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.knowledge.model import KnowledgeBase
from src.modules.knowledge.retrieval import retrieve
from test.test_knowledge_rag import _create_kb_document


@pytest.mark.asyncio(loop_scope="session")
async def test_retrieval_old_rr_view_uses_current_rebuilt_embedding_dimension(
    monkeypatch,
):
    async with AsyncSessionLocal() as db:
        kb, doc = await _create_kb_document(db, dim=4)
        doc.status = "completed"
        await db.commit()
        kid = kb.id
    async with AsyncSessionLocal() as reader:
        assert (
            await reader.scalar(
                select(KnowledgeBase.embedding_dim).where(KnowledgeBase.id == kid)
            )
            == 4
        )
        async with AsyncSessionLocal() as writer:
            kb = await writer.get(KnowledgeBase, kid)
            kb.embedding_dim = kb.indexed_embedding_dim = 2
            await writer.commit()
        embed = AsyncMock(return_value=SimpleNamespace(vectors=[[1, 0]]))
        search = AsyncMock(return_value=[])
        monkeypatch.setattr("src.modules.knowledge.retrieval.embed_texts", embed)
        monkeypatch.setattr("src.infra.milvus_client.search_dense", search)
        await retrieve(
            reader,
            [kid],
            "query",
            strategy="vector",
            top_k=3,
            similarity_threshold=0,
            usage_ctx=None,
        )
        assert embed.await_args.kwargs["dimensions"] == 2
