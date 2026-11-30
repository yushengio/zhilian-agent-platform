from dataclasses import dataclass, replace
from typing import Any

from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.infra import milvus_client
from src.infra.embedding_client import embed_texts
from src.modules.knowledge.model import Document, KnowledgeBase, Segment
from src.modules.usage.service import UsageContext


@dataclass
class RetrievedChunk:
    segment_id: int
    document_id: int
    document_name: str
    content: str
    score: float
    position: int
    vector_score: float | None = None
    bm25_score: float | None = None


def _raw_score(hit: dict[str, Any]) -> float:
    return float(hit.get("distance", hit.get("score", 0.0)))


def _entity(hit: dict[str, Any]) -> dict[str, Any]:
    entity = hit.get("entity")
    return entity if isinstance(entity, dict) else hit


def _segment_id(hit: dict[str, Any]) -> int:
    return int(hit.get("id", _entity(hit).get("segment_id", 0)))


def _cosine_score(hit: dict[str, Any]) -> float:
    return max(0.0, min(1.0, (_raw_score(hit) + 1.0) / 2.0))


async def retrieve(
    db: AsyncSession,
    kb_ids: list[int],
    query: str,
    *,
    strategy: str,
    top_k: int,
    similarity_threshold: float,
    usage_ctx: UsageContext | None,
    count_hits: bool = False,
) -> list[RetrievedChunk]:
    if not query or not query.strip() or not kb_ids or top_k <= 0:
        return []
    if strategy not in {"vector", "fulltext", "hybrid"}:
        raise ValueError("strategy must be vector, fulltext, or hybrid")
    # 与管理操作统一先知识库后文档的锁序，模型/维度也必须是当前事实。
    kbs = list(
        (
            await db.scalars(
                select(KnowledgeBase)
                .where(KnowledgeBase.id.in_(kb_ids))
                .order_by(KnowledgeBase.id)
                .with_for_update(read=True, skip_locked=True)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    if not kbs:
        return []
    # 共享当前读锁覆盖外部检索与正文读取；编辑/处理先锁文档，因此不能跨索引版本配对。
    # 共享锁允许多个检索并发，由调用者提交/关闭事务时释放。
    documents = list(
        (
            await db.scalars(
                select(Document)
                .where(
                    Document.knowledge_base_id.in_([kb.id for kb in kbs]),
                    Document.status == "completed",
                )
                .order_by(Document.id)
                .with_for_update(read=True, skip_locked=True)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    document_names = {doc.id: doc.file_name for doc in documents}
    eligible_kbs = {doc.knowledge_base_id for doc in documents}
    kbs = [kb for kb in kbs if kb.id in eligible_kbs]
    if not kbs:
        return []

    vectors: dict[tuple[str, int], list[float]] = {}
    if strategy in {"vector", "hybrid"}:
        max_dimensions: dict[str, int] = {}
        for kb in kbs:
            max_dimensions[kb.embedding_model] = max(
                max_dimensions.get(kb.embedding_model, 0), kb.embedding_dim
            )
        model_vectors: dict[str, list[float]] = {}
        for model_name, dimensions in max_dimensions.items():
            kb = next(item for item in kbs if item.embedding_model == model_name)
            context = (
                replace(usage_ctx)
                if usage_ctx
                else UsageContext(source="embedding_query")
            )
            context.source = "embedding_query"
            context.knowledge_base_id = context.knowledge_base_id or kb.id
            context.model_name = model_name
            result = await embed_texts(
                [query],
                source="embedding_query",
                usage_context=context,
                model_name=model_name,
                dimensions=dimensions,
            )
            model_vectors[model_name] = result.vectors[0]
        for kb in kbs:
            vectors[(kb.embedding_model, kb.embedding_dim)] = model_vectors[
                kb.embedding_model
            ][: kb.embedding_dim]

    candidates: dict[int, dict[str, Any]] = {}
    rrf_scores: dict[int, float] = {}
    dense_hits_by_kb: dict[int, list[dict[str, Any]]] = {}
    sparse_hits_by_kb: dict[int, list[dict[str, Any]]] = {}
    fetch_limit = top_k * 3
    for kb in kbs:
        if strategy in {"vector", "hybrid"}:
            dense_hits = await milvus_client.search_dense(
                kb.id, vectors[(kb.embedding_model, kb.embedding_dim)], fetch_limit
            )
            dense_hits = [
                hit for hit in dense_hits if _cosine_score(hit) >= similarity_threshold
            ]
            dense_hits_by_kb[kb.id] = dense_hits
            for rank, hit in enumerate(dense_hits, 1):
                sid = _segment_id(hit)
                candidates.setdefault(
                    sid, {"vector_score": None, "bm25_score": None, "scores": []}
                )
                candidates[sid]["vector_score"] = _cosine_score(hit)
                candidates[sid]["scores"].append(_cosine_score(hit))

        if strategy in {"fulltext", "hybrid"}:
            sparse_hits = await milvus_client.search_sparse(kb.id, query, fetch_limit)
            sparse_hits_by_kb[kb.id] = sparse_hits
            for rank, hit in enumerate(sparse_hits, 1):
                sid = _segment_id(hit)
                candidates.setdefault(
                    sid, {"vector_score": None, "bm25_score": None, "scores": []}
                )
                candidates[sid]["bm25_score"] = _raw_score(hit)

    if strategy == "hybrid":
        # 合并同一检索通道的所有知识库结果后统一排名，避免每库第一名并列。
        for channel in (dense_hits_by_kb, sparse_hits_by_kb):
            merged = sorted(
                (hit for hits in channel.values() for hit in hits),
                key=_raw_score,
                reverse=True,
            )
            for rank, hit in enumerate(merged, 1):
                sid = _segment_id(hit)
                rrf_scores[sid] = rrf_scores.get(sid, 0.0) + 1 / (60 + rank)
        max_rrf = max(rrf_scores.values(), default=0.0)
        for sid, value in rrf_scores.items():
            candidates[sid]["score"] = value / max_rrf if max_rrf else 0.0
    elif strategy == "fulltext":
        for hits in sparse_hits_by_kb.values():
            maximum = max((_raw_score(hit) for hit in hits), default=0.0)
            for hit in hits:
                candidates[_segment_id(hit)]["score"] = (
                    _raw_score(hit) / maximum if maximum > 0 else 0.0
                )
    else:
        for candidate in candidates.values():
            candidate["score"] = max(candidate["scores"], default=0.0)

    ranked = sorted(candidates.items(), key=lambda item: item[1]["score"], reverse=True)
    segment_ids = [sid for sid, _ in ranked]
    if not segment_ids:
        return []
    result = await db.execute(
        select(Segment)
        .where(
            Segment.id.in_(segment_ids),
            Segment.document_id.in_(document_names),
            Segment.embedding_status == "indexed",
        )
        .order_by(Segment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    # 只锁分段表，不把文档共享锁升级为排他锁，避免并行检索的锁升级死锁。
    rows = {
        segment.id: (segment, document_names[segment.document_id])
        for segment in result.scalars().all()
    }
    chunks: list[RetrievedChunk] = []
    missing = []
    for sid, candidate in ranked:
        row = rows.get(sid)
        if row is None:
            missing.append(sid)
            continue
        segment, file_name = row
        chunks.append(
            RetrievedChunk(
                segment_id=segment.id,
                document_id=segment.document_id,
                document_name=file_name,
                content=segment.content,
                score=float(candidate["score"]),
                position=segment.position,
                vector_score=candidate["vector_score"],
                bm25_score=candidate["bm25_score"],
            )
        )
        if len(chunks) >= top_k:
            break
    if missing:
        logger.warning(f"Milvus 返回但 MySQL 不存在的分段已跳过: {missing[:20]}")
    if count_hits and chunks:
        await db.execute(
            update(Segment)
            .where(Segment.id.in_([chunk.segment_id for chunk in chunks]))
            .values(hit_count=Segment.hit_count + 1)
        )
    return chunks


async def _has_completed_document(db: AsyncSession, kb_id: int) -> bool:
    return bool(
        await db.scalar(
            select(Document.id)
            .where(Document.knowledge_base_id == kb_id, Document.status == "completed")
            .limit(1)
        )
    )
