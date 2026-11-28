from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, require_permission
from src.infra.database import get_db
from src.modules.audit.service import audit_write_routes
from src.modules.model.schema import ModelCreate, ModelRead, ModelUpdate
from src.modules.model.service import ModelService

router = APIRouter(prefix="/models", tags=["模型管理"])


def get_model_service(db: AsyncSession = Depends(get_db)) -> ModelService:
    return ModelService(db)


@router.post(
    "",
    response_model=ResponseSchema[ModelRead],
    summary="添加模型",
    dependencies=[Depends(require_permission("model:create"))],
)
async def create_model(
    data: ModelCreate,
    svc: ModelService = Depends(get_model_service),
):
    result = await svc.create_model(data)
    return ResponseSchema(data=result)


@router.get(
    "",
    response_model=ResponseSchema[PageResult[ModelRead]],
    summary="模型列表",
    dependencies=[Depends(require_permission("model:read"))],
)
async def list_models(
    params: PageParams = Depends(),
    provider_id: int | None = Query(None, description="按供应商筛选"),
    svc: ModelService = Depends(get_model_service),
):
    page_result = await svc.list_models(params, provider_id)
    return ResponseSchema(data=page_result)


@router.get(
    "/{model_id}",
    response_model=ResponseSchema[ModelRead],
    summary="模型详情",
    dependencies=[Depends(require_permission("model:read"))],
)
async def get_model(
    model_id: int,
    svc: ModelService = Depends(get_model_service),
):
    result = await svc.get_model(model_id)
    return ResponseSchema(data=result)


@router.put(
    "/{model_id}",
    response_model=ResponseSchema[ModelRead],
    summary="更新模型",
    dependencies=[Depends(require_permission("model:update"))],
)
async def update_model(
    model_id: int,
    data: ModelUpdate,
    svc: ModelService = Depends(get_model_service),
):
    result = await svc.update_model(model_id, data)
    return ResponseSchema(data=result)


@router.delete(
    "/{model_id}",
    response_model=ResponseSchema,
    summary="删除模型",
    dependencies=[Depends(require_permission("model:delete"))],
)
async def delete_model(
    model_id: int,
    svc: ModelService = Depends(get_model_service),
):
    await svc.delete_model(model_id)
    return ResponseSchema(message="删除成功")


audit_write_routes(router, "model")
