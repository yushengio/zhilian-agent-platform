import asyncio
import hashlib
import secrets
from datetime import datetime, timezone

import anyio
from loguru import logger
from sqlalchemy import func, select, update

from src.core.config import get_settings
from src.core.exceptions import BizException
from src.infra import milvus_client
from src.infra.database import AsyncSessionLocal
from src.infra.embedding_client import embed_texts
from src.infra.minio_client import download_file
from src.infra.redis_cache import get_redis_client
from src.modules.knowledge.model import Document, KnowledgeBase, Segment
from src.modules.knowledge.processing.chunker import chunk_text
from src.modules.knowledge.processing.parsers import clean_text, count_tokens, parse
from src.modules.usage.service import UsageContext

_settings = get_settings()
_index_semaphore = asyncio.Semaphore(max(1, _settings.KB_INDEX_CONCURRENCY))
_recovery_tasks: dict[int, asyncio.Task] = {}


async def _release_lock(redis, key: str, value: str) -> None:
    await redis.eval(
        "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
        1,
        key,
        value,
    )


async def _renew_lock(
    redis,
    key: str,
    value: str,
    *,
    holder: asyncio.Task | None = None,
    interval: float = 60,
):
    while True:
        await asyncio.sleep(interval)
        try:
            renewed = await redis.eval(
                "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], 300) else return 0 end",
                1,
                key,
                value,
            )
            if renewed:
                continue
        except Exception as exc:
            logger.warning(f"文档租约续期失败，异常类型: {type(exc).__name__}")
        if holder is not None:
            holder.cancel()
        return


async def process_document(document_id: int, *, only_pending: bool = False) -> None:
    async with _index_semaphore:
        redis = await get_redis_client()
        lock_key = f"kb:doc:{document_id}:lock"
        lock_value = secrets.token_urlsafe(16)
        locked = await redis.set(lock_key, lock_value, nx=True, ex=300)
        if not locked:
            return
        renewal = asyncio.create_task(
            _renew_lock(redis, lock_key, lock_value, holder=asyncio.current_task())
        )
        try:
            if only_pending:
                async with AsyncSessionLocal() as db:
                    doc = await db.get(Document, document_id)
                    if doc is None or doc.status not in {"pending", "processing"}:
                        return
            await _process_document(document_id)
        except Exception as exc:
            logger.exception(f"文档处理失败: document_id={document_id}")
            safe_value_error = (
                str(exc)
                if isinstance(exc, ValueError)
                and any("\u4e00" <= char <= "\u9fff" for char in str(exc))
                else None
            )
            message = (
                exc.message
                if isinstance(exc, BizException)
                else safe_value_error or "文档处理失败，请检查文件或配置后重试"
            )
            async with AsyncSessionLocal() as db:
                doc = await db.get(Document, document_id)
                if doc:
                    # 所有最终状态写入统一先父后子，不能持文档写锁再争抢父锁。
                    await db.execute(
                        select(KnowledgeBase.id)
                        .where(KnowledgeBase.id == doc.knowledge_base_id)
                        .with_for_update()
                    )
                    doc.status = "failed"
                    doc.progress = 0
                    doc.error_message = message[:500]
                    db.add(doc)
                    await _refresh_knowledge_status(db, doc.knowledge_base_id)
                    await db.commit()
        finally:
            renewal.cancel()
            await asyncio.gather(renewal, return_exceptions=True)
            try:
                await _release_lock(redis, lock_key, lock_value)
            except Exception as exc:
                logger.warning(f"释放文档处理锁失败，异常类型: {type(exc).__name__}")


async def _process_document(document_id: int) -> None:
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        if not doc:
            return
        kb = await db.get(KnowledgeBase, doc.knowledge_base_id)
        if not kb:
            raise ValueError("所属知识库不存在")
        doc.status = "processing"
        doc.progress = 5
        doc.error_message = None
        await db.commit()
        document_info = {
            "knowledge_base_id": doc.knowledge_base_id,
            "minio_path": doc.minio_path,
            "file_type": doc.file_type,
            "embedding_model": kb.embedding_model,
            "embedding_dim": kb.embedding_dim,
            "chunk_method": kb.chunk_method,
            "chunk_size": kb.chunk_size,
            "chunk_overlap": kb.chunk_overlap,
        }

    if not document_info["minio_path"]:
        raise ValueError("文档文件路径不存在")
    file_bytes = await asyncio.to_thread(download_file, document_info["minio_path"])
    parsed = await asyncio.to_thread(parse, file_bytes, document_info["file_type"])
    cleaned = clean_text(parsed)
    chunks = chunk_text(
        cleaned,
        document_info["chunk_method"],
        document_info["chunk_size"],
        document_info["chunk_overlap"],
    )
    async with AsyncSessionLocal() as db:
        doc = await db.get(Document, document_id)
        if not doc:
            return
        doc.progress = 30
        await db.commit()

        existing = list(
            (
                await db.scalars(
                    select(Segment)
                    .where(Segment.document_id == document_id)
                    .order_by(Segment.position)
                )
            ).all()
        )
        by_position = {segment.position: segment for segment in existing}
        desired_hashes = [
            hashlib.sha256(content.encode("utf-8")).hexdigest() for content in chunks
        ]
        retained_ids: set[int] = set()
        selected: list[Segment] = []
        for position, (content, content_hash) in enumerate(zip(chunks, desired_hashes)):
            segment = by_position.get(position)
            if segment and segment.content_hash == content_hash:
                retained_ids.add(segment.id)
                selected.append(segment)
                continue
            segment = Segment(
                knowledge_base_id=document_info["knowledge_base_id"],
                document_id=document_id,
                position=position,
                content=content,
                content_hash=content_hash,
                word_count=len(content),
                token_count=await asyncio.to_thread(count_tokens, content),
                embedding_status="pending",
            )
            db.add(segment)
            selected.append(segment)
        await db.flush()
        removed = [
            segment
            for segment in existing
            if segment.id not in retained_ids and segment not in selected
        ]
        removed_ids = [segment.id for segment in removed]
        if removed_ids:
            await milvus_client.delete_by_segment_ids(
                document_info["knowledge_base_id"], removed_ids
            )
            await db.execute(
                update(Segment)
                .where(Segment.id.in_(removed_ids))
                .values(embedding_status="pending")
            )
            for segment in removed:
                await db.delete(segment)
        await db.commit()
        segment_ids = [segment.id for segment in selected]

    await milvus_client.ensure_collection(
        document_info["knowledge_base_id"], document_info["embedding_dim"]
    )
    pending_segments: list[Segment] = []
    async with AsyncSessionLocal() as db:
        if segment_ids:
            pending_segments = list(
                (
                    await db.scalars(
                        select(Segment)
                        .where(
                            Segment.id.in_(segment_ids),
                            Segment.embedding_status != "indexed",
                        )
                        .order_by(Segment.position)
                    )
                ).all()
            )
    batches = [
        pending_segments[i : i + max(1, _settings.EMBEDDING_BATCH_SIZE)]
        for i in range(0, len(pending_segments), max(1, _settings.EMBEDDING_BATCH_SIZE))
    ]
    for batch_index, batch in enumerate(batches):
        usage = UsageContext(
            source="embedding_index",
            knowledge_base_id=document_info["knowledge_base_id"],
            document_id=document_id,
        )
        embedded = await embed_texts(
            [segment.content for segment in batch],
            source="embedding_index",
            usage_context=usage,
            model_name=document_info["embedding_model"],
            dimensions=document_info["embedding_dim"],
        )
        rows = [
            {
                "segment_id": segment.id,
                "document_id": document_id,
                "content": segment.content[:8192],
                "dense": vector,
            }
            for segment, vector in zip(batch, embedded.vectors)
        ]
        await milvus_client.upsert_segments(document_info["knowledge_base_id"], rows)
        async with AsyncSessionLocal() as db:
            for segment in batch:
                current = await db.get(Segment, segment.id)
                if current:
                    current.embedding_status = "indexed"
            doc = await db.get(Document, document_id)
            if doc:
                doc.progress = 30 + int(65 * (batch_index + 1) / max(1, len(batches)))
            await db.commit()

    async with AsyncSessionLocal() as db:
        kb = await db.scalar(
            select(KnowledgeBase)
            .where(KnowledgeBase.id == document_info["knowledge_base_id"])
            .with_for_update()
        )
        doc = await db.scalar(
            select(Document).where(Document.id == document_id).with_for_update()
        )
        if not doc or not kb:
            return
        all_segments = list(
            (
                await db.scalars(
                    select(Segment).where(Segment.document_id == document_id)
                )
            ).all()
        )
        doc.status = "completed"
        doc.progress = 100
        doc.segment_count = len(all_segments)
        doc.word_count = len(cleaned)
        doc.token_count = await asyncio.to_thread(count_tokens, cleaned)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        doc.processed_at = now
        doc.error_message = None
        kb = await db.get(KnowledgeBase, document_info["knowledge_base_id"])
        if kb:
            kb.segment_count = (
                await db.scalar(
                    select(func.count(Segment.id)).where(
                        Segment.knowledge_base_id == kb.id
                    )
                )
                or 0
            )
            await _refresh_knowledge_status(db, kb.id)
            kb.last_indexed_at = now
            kb.indexed_embedding_model = document_info["embedding_model"]
            kb.indexed_embedding_dim = document_info["embedding_dim"]
        await db.commit()


async def _refresh_knowledge_status(db, kb_id: int) -> str:
    with db.no_autoflush:
        await db.execute(
            select(KnowledgeBase.id).where(KnowledgeBase.id == kb_id).with_for_update()
        )
    await db.flush()
    docs = list(
        (
            await db.scalars(
                select(Document)
                .where(Document.knowledge_base_id == kb_id)
                .order_by(Document.id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    if not docs:
        status = "empty"
    elif any(doc.status in {"pending", "processing"} for doc in docs):
        status = "indexing"
    elif all(doc.status == "failed" for doc in docs):
        status = "error"
    else:
        status = "ready"
    kb = await db.scalar(
        select(KnowledgeBase)
        .where(KnowledgeBase.id == kb_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if kb:
        kb.status = status
        kb.document_count = len(docs)
        kb.segment_count = (
            await db.scalar(
                select(func.count(Segment.id))
                .where(Segment.knowledge_base_id == kb_id)
                .with_for_update()
            )
            or 0
        )
    return status


async def recover_pending_documents() -> int:
    redis = await get_redis_client()
    recovery_key = "kb:recover:lock"
    lock_value = secrets.token_urlsafe(16)
    if not await redis.set(recovery_key, lock_value, nx=True, ex=120):
        return 0
    scheduled = 0
    try:
        async with AsyncSessionLocal() as db:
            ids = list(
                (
                    await db.scalars(
                        select(Document.id)
                        .where(Document.status.in_(["pending", "processing"]))
                        .order_by(Document.id)
                    )
                ).all()
            )
        for document_id in ids:
            # 有效租约属于活跃处理者；失主租约到期后由周期恢复重试，不能强删活锁。
            if document_id in _recovery_tasks or await redis.exists(
                f"kb:doc:{document_id}:lock"
            ):
                continue
            task = asyncio.create_task(process_document(document_id, only_pending=True))
            _recovery_tasks[document_id] = task
            task.add_done_callback(
                lambda _task, did=document_id: _recovery_tasks.pop(did, None)
            )
            scheduled += 1
    finally:
        with anyio.CancelScope(shield=True):
            await _release_lock(redis, recovery_key, lock_value)
    return scheduled


async def stop_recovery_tasks():
    tasks = list(_recovery_tasks.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
