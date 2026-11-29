import asyncio
import hashlib
import time
import uuid

from fastapi import BackgroundTasks
from loguru import logger
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult
from src.core.config import get_settings
from src.core.deps import PageParams
from src.core.exceptions import BizException
from src.infra import milvus_client
from src.infra.database import background_after_commit
from src.infra.embedding_client import embed_texts
from src.infra.minio_client import delete_object, upload_file
from src.modules.knowledge.model import Document, KnowledgeBase, Segment
from src.modules.knowledge.processing.parsers import SUPPORTED_FILE_TYPES, count_tokens
from src.modules.knowledge.processing.pipeline import (
    _refresh_knowledge_status,
    process_document,
)
from src.modules.knowledge.repository import (
    DocumentRepository,
    KnowledgeBaseRepository,
    SegmentRepository,
)
from src.modules.knowledge.retrieval import retrieve
from src.modules.knowledge.schema import (
    DocumentRead,
    KnowledgeBaseConfigUpdate,
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
    RetrievalTestRequest,
    RetrievalTestResponse,
    RetrievalTestResult,
    SegmentRead,
    SegmentUpdate,
)
from src.modules.usage.service import UsageContext


class KnowledgeService:
    def __init__(self, db: AsyncSession):
        self.kb_repo = KnowledgeBaseRepository(db)
        self.doc_repo = DocumentRepository(db)
        self.seg_repo = SegmentRepository(db)
        self.db = db

    # ===== 知识库 CRUD =====

    async def create_kb(
        self, data: KnowledgeBaseCreate, current_user: str = None
    ) -> KnowledgeBaseRead:
        settings = get_settings()
        if data.embedding_model != settings.EMBEDDING_MODEL:
            raise BizException(code=43012, message="仅支持当前环境配置的向量化模型")
        kb = KnowledgeBase(
            name=data.name,
            description=data.description,
            embedding_model=data.embedding_model,
            embedding_dim=settings.EMBEDDING_DIM,
            indexed_embedding_model=data.embedding_model,
            indexed_embedding_dim=settings.EMBEDDING_DIM,
            chunk_method=data.chunk_method,
            chunk_size=data.chunk_size,
            chunk_overlap=data.chunk_overlap,
            retrieval_strategy=data.retrieval_strategy,
            top_k=data.top_k,
            similarity_threshold=data.similarity_threshold,
            created_by=current_user,
        )
        kb = await self.kb_repo.create(kb)
        return KnowledgeBaseRead.model_validate(kb)

    async def get_kb(self, kb_id: int) -> KnowledgeBaseRead:
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        return KnowledgeBaseRead.model_validate(kb)

    async def list_kbs(self, params: PageParams) -> PageResult[KnowledgeBaseRead]:
        items, total = await self.kb_repo.search_page(
            offset=params.offset,
            limit=params.page_size,
            keyword=params.keyword,
        )
        return PageResult(
            items=[KnowledgeBaseRead.model_validate(kb) for kb in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def update_kb(
        self, kb_id: int, data: KnowledgeBaseUpdate
    ) -> KnowledgeBaseRead:
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        if data.name is not None:
            kb.name = data.name
        if data.description is not None:
            kb.description = data.description
        settings = get_settings()
        if (
            data.embedding_model is not None
            and data.embedding_model != settings.EMBEDDING_MODEL
        ):
            raise BizException(code=43012, message="仅支持当前环境配置的向量化模型")
        reindex_required = (
            data.embedding_model is not None
            and data.embedding_model != kb.embedding_model
        )
        if data.embedding_model is not None:
            kb.embedding_model = data.embedding_model
        kb = await self.kb_repo.update(kb)
        kb.reindex_required = reindex_required
        return KnowledgeBaseRead.model_validate(kb)

    async def update_kb_config(
        self, kb_id: int, data: KnowledgeBaseConfigUpdate
    ) -> KnowledgeBaseRead:
        """更新分段策略和检索策略配置"""
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        settings = get_settings()
        if (
            data.embedding_model is not None
            and data.embedding_model != settings.EMBEDDING_MODEL
        ):
            raise BizException(code=43012, message="仅支持当前环境配置的向量化模型")
        if data.embedding_dim is not None and data.embedding_dim not in {
            256,
            512,
            768,
            1024,
        }:
            raise BizException(
                code=43013, message="embedding_dim 仅允许 256、512、768、1024"
            )
        old_index_config = (
            kb.embedding_model,
            kb.embedding_dim,
            kb.chunk_method,
            kb.chunk_size,
            kb.chunk_overlap,
        )
        if data.embedding_model is not None:
            kb.embedding_model = data.embedding_model
        if data.embedding_dim is not None:
            kb.embedding_dim = data.embedding_dim
        if data.chunk_method is not None:
            kb.chunk_method = data.chunk_method
        if data.chunk_size is not None:
            kb.chunk_size = data.chunk_size
        if data.chunk_overlap is not None:
            kb.chunk_overlap = data.chunk_overlap
        if data.retrieval_strategy is not None:
            kb.retrieval_strategy = data.retrieval_strategy
        if data.top_k is not None:
            kb.top_k = data.top_k
        if data.similarity_threshold is not None:
            kb.similarity_threshold = data.similarity_threshold
        kb = await self.kb_repo.update(kb)
        new_index_config = (
            kb.embedding_model,
            kb.embedding_dim,
            kb.chunk_method,
            kb.chunk_size,
            kb.chunk_overlap,
        )
        kb.reindex_required = old_index_config != new_index_config
        return KnowledgeBaseRead.model_validate(kb)

    async def delete_kb(self, kb_id: int, background_tasks: BackgroundTasks) -> None:
        from src.modules.agent.references import reject_referenced_resource

        await reject_referenced_resource(self.db, "knowledge", kb_id)
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        documents = await self.doc_repo.get_all_by_kb(kb_id)
        minio_paths = [
            document.minio_path for document in documents if document.minio_path
        ]
        await self.kb_repo.delete(kb)
        background_after_commit(self.db, background_tasks, self._drop_milvus_collection, kb_id)
        if minio_paths:
            background_after_commit(self.db, background_tasks, self._delete_minio_objects, minio_paths)
        await self.db.commit()

    @staticmethod
    async def _delete_minio_objects(object_paths: list[str]) -> None:
        for object_path in object_paths:
            try:
                await asyncio.to_thread(delete_object, object_path)
            except Exception as exc:
                logger.warning(f"MinIO 文件清理失败，异常类型: {type(exc).__name__}")

    @staticmethod
    async def _drop_milvus_collection(kb_id: int) -> None:
        try:
            await milvus_client.drop_collection(kb_id)
        except Exception as exc:
            logger.warning(f"Milvus 知识库清理失败，异常类型: {type(exc).__name__}")

    @staticmethod
    async def _delete_milvus_document(kb_id: int, document_id: int) -> None:
        try:
            await milvus_client.delete_by_document(kb_id, document_id)
        except Exception as exc:
            logger.warning(f"Milvus 文档清理失败，异常类型: {type(exc).__name__}")

    @staticmethod
    async def _delete_milvus_segments(kb_id: int, segment_ids: list[int]) -> None:
        try:
            await milvus_client.delete_by_segment_ids(kb_id, segment_ids)
        except Exception as exc:
            logger.warning(f"Milvus 分段清理失败，异常类型: {type(exc).__name__}")

    # ===== 文档管理 =====
    async def upload_document(
        self,
        kb_id: int,
        file_name: str,
        content_type: str,
        file_bytes: bytes,
        current_user: str = None,
        background_tasks: BackgroundTasks = None,
    ) -> DocumentRead:
        """校验并上传文档，事务提交后由后台流水线处理。"""
        from src.core.upload_utils import safe_filename

        file_name = safe_filename(file_name)
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else "bin"
        if ext not in SUPPORTED_FILE_TYPES:
            raise BizException(code=43002, message=f"不支持的文件类型: {ext}")
        allowed_mime = {
            "pdf": {"application/pdf"},
            "docx": {
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            },
            "md": {"text/markdown", "text/plain", "application/octet-stream"},
            "txt": {"text/plain", "application/octet-stream"},
            "html": {"text/html", "application/octet-stream"},
            "csv": {"text/csv", "application/csv", "application/octet-stream"},
        }
        if content_type and content_type not in allowed_mime[ext]:
            raise BizException(
                code=43002, message=f"文件扩展名与 MIME 类型不匹配: {ext}"
            )
        from src.modules.system_settings.service import get_effective_values

        max_file_mb = (await get_effective_values(self.db))["kb_max_file_mb"]
        size_bytes = len(file_bytes)
        if size_bytes > max_file_mb * 1024 * 1024:
            raise BizException(
                code=43014, message=f"文件大小不能超过 {max_file_mb}MB"
            )
        content_hash = hashlib.sha256(file_bytes).hexdigest()
        duplicate = await self.db.scalar(
            select(Document).where(
                Document.knowledge_base_id == kb_id,
                Document.content_hash == content_hash,
                Document.status == "completed",
            )
        )
        if duplicate:
            raise BizException(
                code=43015, message=f"该文件已存在于本知识库：{duplicate.file_name}"
            )

        object_name = f"kb/{kb_id}/{uuid.uuid4().hex}.{ext}"
        await asyncio.to_thread(
            upload_file,
            object_name,
            file_bytes,
            content_type=content_type or "application/octet-stream",
        )
        if size_bytes >= 1024 * 1024:
            file_size_str = f"{size_bytes / 1024 / 1024:.1f}MB"
        else:
            file_size_str = f"{size_bytes / 1024:.1f}KB"
        doc = Document(
            knowledge_base_id=kb_id,
            file_name=file_name,
            file_type=ext,
            file_size=file_size_str,
            file_size_bytes=size_bytes,
            content_hash=content_hash,
            minio_path=object_name,
            status="pending",
            uploaded_by=current_user,
        )
        doc = await self.doc_repo.create(doc)
        kb.document_count += 1
        kb.status = "indexing"
        await self.kb_repo.update(kb)
        # 当前 Starlette 会先运行响应后台任务，再清理 yield 依赖；显式提交确保处理任务能读到文档。
        await self.db.commit()
        if background_tasks is not None:
            background_after_commit(self.db, background_tasks, process_document, doc.id)
            await self.db.commit()
        return DocumentRead.from_orm_with_alias(doc)

    async def list_documents(
        self, kb_id: int, params: PageParams
    ) -> PageResult[DocumentRead]:
        items, total = await self.doc_repo.get_page_by_kb(
            kb_id,
            offset=params.offset,
            limit=params.page_size,
            keyword=params.keyword,
        )
        return PageResult(
            items=[DocumentRead.from_orm_with_alias(d) for d in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def delete_document(
        self, kb_id: int, doc_id: int, background_tasks: BackgroundTasks
    ) -> None:
        doc = await self.doc_repo.get_by_kb_and_id(kb_id, doc_id)
        if not doc:
            raise BizException(code=43002, message="文档不存在")

        object_path = doc.minio_path
        await self.seg_repo.delete_by_document(doc_id)
        await self.doc_repo.delete(doc)
        kb = await self.kb_repo.get_by_id(kb_id)
        if kb:
            kb.document_count = max(0, kb.document_count - 1)
            kb.segment_count = (
                await self.db.scalar(
                    select(func.count(Segment.id)).where(
                        Segment.knowledge_base_id == kb_id
                    )
                )
                or 0
            )
            await _refresh_knowledge_status(self.db, kb_id)
        background_after_commit(self.db, background_tasks, self._delete_milvus_document, kb_id, doc_id)
        if object_path:
            background_after_commit(self.db, background_tasks, self._delete_minio_objects, [object_path])
        await self.db.commit()

    async def retry_document(
        self, kb_id: int, doc_id: int, background_tasks: BackgroundTasks
    ) -> DocumentRead:
        """重试失败的文档"""
        doc = await self.doc_repo.get_by_kb_and_id(kb_id, doc_id)
        if not doc:
            raise BizException(code=43002, message="文档不存在")
        if doc.status != "failed":
            raise BizException(code=43011, message="只有失败的文档才能重试")

        doc.status = "pending"
        doc.progress = 0
        doc.error_message = None
        await self.doc_repo.update(doc)
        await _refresh_knowledge_status(self.db, kb_id)
        background_after_commit(self.db, background_tasks, process_document, doc.id)
        await self.db.commit()
        return DocumentRead.from_orm_with_alias(doc)

    # ===== 分段管理 =====

    async def list_segments(
        self, kb_id: int, params: PageParams, document_id: int | None = None
    ) -> PageResult[SegmentRead]:
        items, total = await self.seg_repo.get_page_by_kb(
            kb_id,
            offset=params.offset,
            limit=params.page_size,
            document_id=document_id,
        )
        return PageResult(
            items=[SegmentRead.model_validate(s) for s in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def list_document_segments(
        self, kb_id: int, doc_id: int, params: PageParams
    ) -> PageResult[SegmentRead]:
        items, total = await self.seg_repo.get_page_by_document(
            kb_id,
            doc_id,
            offset=params.offset,
            limit=params.page_size,
        )
        return PageResult(
            items=[SegmentRead.model_validate(s) for s in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def update_segment(
        self,
        kb_id: int,
        seg_id: int,
        data: SegmentUpdate,
        background_tasks: BackgroundTasks | None = None,
    ) -> SegmentRead:
        seg = await self.seg_repo.get_by_id(seg_id)
        if not seg or seg.knowledge_base_id != kb_id:
            raise BizException(code=43003, message="分段不存在")
        if data.content is not None:
            seg.content = data.content
            seg.word_count = len(data.content)
            seg.token_count = await asyncio.to_thread(count_tokens, data.content)
            seg.content_hash = hashlib.sha256(data.content.encode("utf-8")).hexdigest()
            kb = await self.kb_repo.get_by_id(kb_id)
            try:
                embedded = await embed_texts(
                    [seg.content],
                    source="embedding_index",
                    usage_context=UsageContext(
                        source="embedding_index",
                        knowledge_base_id=kb_id,
                        document_id=seg.document_id,
                    ),
                    model_name=kb.embedding_model,
                    dimensions=kb.embedding_dim,
                )
                await milvus_client.ensure_collection(kb_id, kb.embedding_dim)
                await milvus_client.upsert_segments(
                    kb_id,
                    [
                        {
                            "segment_id": seg.id,
                            "document_id": seg.document_id,
                            "content": seg.content[:8192],
                            "dense": embedded.vectors[0],
                        }
                    ],
                )
                seg.embedding_status = "indexed"
                warning_message = None
            except Exception as exc:
                seg.embedding_status = "failed"
                warning_message = "分段内容已保存，但向量化失败，请稍后重试索引"
                logger.warning(f"编辑分段后向量化失败，异常类型: {type(exc).__name__}")
        seg = await self.seg_repo.update(seg)
        result = SegmentRead.model_validate(seg)
        if data.content is not None and warning_message:
            result.embedding_warning = warning_message
        return result

    async def delete_segment(
        self, kb_id: int, seg_id: int, background_tasks: BackgroundTasks | None = None
    ) -> None:
        seg = await self.seg_repo.get_by_id(seg_id)
        if not seg or seg.knowledge_base_id != kb_id:
            raise BizException(code=43003, message="分段不存在")
        await self.seg_repo.delete(seg)
        if background_tasks is not None:
            background_after_commit(self.db, background_tasks, self._delete_milvus_segments, kb_id, [seg.id])
        doc = await self.doc_repo.get_by_kb_and_id(kb_id, seg.document_id)
        if doc:
            doc.segment_count = max(0, doc.segment_count - 1)
            await self.doc_repo.update(doc)
        kb = await self.kb_repo.get_by_id(kb_id)
        if kb:
            kb.segment_count = (
                await self.db.scalar(
                    select(func.count(Segment.id)).where(
                        Segment.knowledge_base_id == kb_id
                    )
                )
                or 0
            )
        await self.db.commit()

    async def reindex(
        self, kb_id: int, background_tasks: BackgroundTasks
    ) -> dict[str, int]:
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        documents = await self.doc_repo.get_all_by_kb(kb_id)
        if any(doc.status == "processing" for doc in documents):
            raise BizException(code=43016, message="文档正在处理中，请稍后再试")
        model_changed = (
            kb.embedding_model != kb.indexed_embedding_model
            or kb.embedding_dim != kb.indexed_embedding_dim
        )
        if model_changed:
            background_after_commit(self.db, background_tasks, self._drop_milvus_collection, kb_id)
            await self.db.execute(
                update(Segment)
                .where(Segment.knowledge_base_id == kb_id)
                .values(embedding_status="pending")
            )
            kb.indexed_embedding_model = kb.embedding_model
            kb.indexed_embedding_dim = kb.embedding_dim
        kb.index_version += 1
        kb.status = "indexing" if documents else "empty"
        for document in documents:
            document.status = "pending"
            document.progress = 0
            document.error_message = None
            background_after_commit(self.db, background_tasks, process_document, document.id)
        await self.db.commit()
        return {"documents": len(documents)}

    # ===== 检索测试 =====

    async def retrieval_test(
        self, kb_id: int, data: RetrievalTestRequest
    ) -> RetrievalTestResponse:
        kb = await self.kb_repo.get_by_id(kb_id)
        if not kb:
            raise BizException(code=43001, message="知识库不存在")
        strategy = data.strategy or kb.retrieval_strategy
        top_k = data.top_k or kb.top_k
        threshold = (
            data.similarity_threshold
            if data.similarity_threshold is not None
            else kb.similarity_threshold
        )
        started = time.perf_counter()
        chunks = await retrieve(
            self.db,
            [kb_id],
            data.query,
            strategy=strategy,
            top_k=top_k,
            similarity_threshold=threshold,
            usage_ctx=UsageContext(source="embedding_query"),
            count_hits=False,
        )
        results = [RetrievalTestResult(**chunk.__dict__) for chunk in chunks]
        return RetrievalTestResponse(
            results=results,
            latency_ms=int((time.perf_counter() - started) * 1000),
            strategy=strategy,
        )
