from fastapi import APIRouter, BackgroundTasks, Depends, File, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, get_current_user, require_permission
from src.core.upload_utils import read_upload, safe_filename
from src.infra.database import get_db
from src.modules.audit.service import audit_write_routes
from src.modules.knowledge.schema import (
    DocumentRead,
    KnowledgeBaseConfigUpdate,
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
    RetrievalTestRequest,
    RetrievalTestResponse,
    SegmentRead,
    SegmentUpdate,
)
from src.modules.knowledge.service import KnowledgeService
from src.modules.user.model import User

router = APIRouter(prefix="/knowledge-bases", tags=["知识库管理"])


def get_knowledge_service(db: AsyncSession = Depends(get_db)) -> KnowledgeService:
    return KnowledgeService(db)


# ===== 知识库 CRUD =====


@router.post(
    "",
    response_model=ResponseSchema[KnowledgeBaseRead],
    summary="创建知识库",
    dependencies=[Depends(require_permission("knowledge:create"))],
)
async def create_kb(
    data: KnowledgeBaseCreate,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.create_kb(data)
    return ResponseSchema(data=result)


@router.get(
    "",
    response_model=ResponseSchema[PageResult[KnowledgeBaseRead]],
    summary="知识库列表",
    dependencies=[Depends(require_permission("knowledge:read"))],
)
async def list_kbs(
    params: PageParams = Depends(),
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    page_result = await svc.list_kbs(params)
    return ResponseSchema(data=page_result)


@router.get(
    "/{kb_id}",
    response_model=ResponseSchema[KnowledgeBaseRead],
    summary="知识库详情",
    dependencies=[Depends(require_permission("knowledge:read"))],
)
async def get_kb(
    kb_id: int,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.get_kb(kb_id)
    return ResponseSchema(data=result)


@router.put(
    "/{kb_id}",
    response_model=ResponseSchema[KnowledgeBaseRead],
    summary="更新知识库",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def update_kb(
    kb_id: int,
    data: KnowledgeBaseUpdate,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.update_kb(kb_id, data)
    return ResponseSchema(data=result)


@router.put(
    "/{kb_id}/config",
    response_model=ResponseSchema[KnowledgeBaseRead],
    summary="更新分段/检索配置",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def update_kb_config(
    kb_id: int,
    data: KnowledgeBaseConfigUpdate,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.update_kb_config(kb_id, data)
    return ResponseSchema(data=result)


@router.delete(
    "/{kb_id}",
    response_model=ResponseSchema,
    summary="删除知识库",
    dependencies=[Depends(require_permission("knowledge:delete"))],
)
async def delete_kb(
    kb_id: int,
    background_tasks: BackgroundTasks,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    await svc.delete_kb(kb_id, background_tasks)
    return ResponseSchema(message="删除成功")


# ===== 文档管理 =====


@router.post(
    "/{kb_id}/documents",
    response_model=ResponseSchema[DocumentRead],
    summary="上传文档",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def upload_document(
    kb_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    file: UploadFile = File(...),
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    from src.modules.system_settings.service import get_effective_values

    values = await get_effective_values(svc.db)
    file_name = safe_filename(file.filename)
    file_bytes = await read_upload(file, values["kb_max_file_mb"] * 1024 * 1024, request.headers.get("content-length"))
    resp = await svc.upload_document(
        kb_id=kb_id,
        file_name=file_name,
        content_type=file.content_type,
        file_bytes=file_bytes,
        current_user=str(user.id),
        background_tasks=background_tasks,
    )
    return ResponseSchema(data=resp)


@router.get(
    "/{kb_id}/documents",
    response_model=ResponseSchema[PageResult[DocumentRead]],
    summary="文档列表",
    dependencies=[Depends(require_permission("knowledge:read"))],
)
async def list_documents(
    kb_id: int,
    params: PageParams = Depends(),
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    page_result = await svc.list_documents(kb_id, params)
    return ResponseSchema(data=page_result)


@router.delete(
    "/{kb_id}/documents/{doc_id}",
    response_model=ResponseSchema,
    summary="删除文档",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def delete_document(
    kb_id: int,
    doc_id: int,
    background_tasks: BackgroundTasks,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    await svc.delete_document(kb_id, doc_id, background_tasks)
    return ResponseSchema(message="删除成功")


@router.post(
    "/{kb_id}/documents/{doc_id}/retry",
    response_model=ResponseSchema[DocumentRead],
    summary="重试失败文档",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def retry_document(
    kb_id: int,
    doc_id: int,
    background_tasks: BackgroundTasks,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.retry_document(kb_id, doc_id, background_tasks)
    return ResponseSchema(data=result)


@router.get(
    "/{kb_id}/documents/{doc_id}/segments",
    response_model=ResponseSchema[PageResult[SegmentRead]],
    summary="文档分段列表",
    dependencies=[Depends(require_permission("knowledge:read"))],
)
async def list_document_segments(
    kb_id: int,
    doc_id: int,
    params: PageParams = Depends(),
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    page_result = await svc.list_document_segments(kb_id, doc_id, params)
    return ResponseSchema(data=page_result)


# ===== 分段管理 =====


@router.get(
    "/{kb_id}/segments",
    response_model=ResponseSchema[PageResult[SegmentRead]],
    summary="分段列表",
    dependencies=[Depends(require_permission("knowledge:read"))],
)
async def list_segments(
    kb_id: int,
    params: PageParams = Depends(),
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    page_result = await svc.list_segments(kb_id, params)
    return ResponseSchema(data=page_result)


@router.put(
    "/{kb_id}/segments/{seg_id}",
    response_model=ResponseSchema[SegmentRead],
    summary="编辑分段",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def update_segment(
    kb_id: int,
    seg_id: int,
    data: SegmentUpdate,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.update_segment(kb_id, seg_id, data)
    return ResponseSchema(data=result)


@router.delete(
    "/{kb_id}/segments/{seg_id}",
    response_model=ResponseSchema,
    summary="删除分段",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def delete_segment(
    kb_id: int,
    seg_id: int,
    background_tasks: BackgroundTasks,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    await svc.delete_segment(kb_id, seg_id, background_tasks)
    return ResponseSchema(message="删除成功")


@router.post(
    "/{kb_id}/retrieval-test",
    response_model=ResponseSchema[RetrievalTestResponse],
    summary="检索测试",
    dependencies=[Depends(require_permission("knowledge:read"))],
)
async def retrieval_test(
    kb_id: int,
    data: RetrievalTestRequest,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    results = await svc.retrieval_test(kb_id, data)
    return ResponseSchema(data=results)


@router.post(
    "/{kb_id}/reindex",
    response_model=ResponseSchema[dict[str, int]],
    summary="重建知识库索引",
    dependencies=[Depends(require_permission("knowledge:update"))],
)
async def reindex(
    kb_id: int,
    background_tasks: BackgroundTasks,
    svc: KnowledgeService = Depends(get_knowledge_service),
):
    result = await svc.reindex(kb_id, background_tasks)
    return ResponseSchema(data=result)


audit_write_routes(router, "knowledge")
