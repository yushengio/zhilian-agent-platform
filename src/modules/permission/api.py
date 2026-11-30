from fastapi import APIRouter, Query
from fastapi.params import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, require_permission
from src.infra.database import get_db
from src.modules.audit.service import audit_write_routes
from src.modules.permission.schema import (
    PermissionCreate,
    PermissionRead,
    PermissionUpdate,
)
from src.modules.permission.service import PermissionService

router = APIRouter(prefix="/permissions", tags=["权限"])


def get_permission_service(db: AsyncSession = Depends(get_db)) -> PermissionService:
    return PermissionService(db)


@router.get(
    "/search",
    response_model=ResponseSchema[PageResult[PermissionRead]],
    summary="分页搜索权限",
    dependencies=[Depends(require_permission("permission:read"))],
)
async def list_search_results(
    svc: PermissionService = Depends(get_permission_service),
    params: PageParams = Depends(),
):
    """分页搜索权限"""
    perms, total_count = await svc.search_page(
        params.offset, params.page_size, params.keyword
    )

    # 列表推导式
    perms = [PermissionRead.model_validate(p) for p in perms]

    return ResponseSchema(
        data=PageResult(
            items=perms,
            total=total_count,
            page=params.page,
            page_size=params.page_size,
        )
    )


# GET	/api/v1/permissions/{permission_id}	权限详情
@router.get(
    "/{permission_id}",
    response_model=ResponseSchema[PermissionRead],
    summary="获取权限详情",
    dependencies=[Depends(require_permission("permission:read"))],
)
async def get_permission(
    permission_id: int, svc: PermissionService = Depends(get_permission_service)
):
    # 查到数据库的 permission； api 调用 service
    perm = await svc.get_permission(permission_id)

    # api 封装返回值； 把 entity 转成 vo(value object)
    return ResponseSchema(data=PermissionRead.model_validate(perm))


@router.get(
    "",
    response_model=ResponseSchema[PageResult[PermissionRead]],
    summary="获取权限列表",
    dependencies=[Depends(require_permission("permission:read"))],
)
@router.get(
    "/",
    response_model=ResponseSchema[PageResult[PermissionRead]],
    summary="获取权限列表",
    dependencies=[Depends(require_permission("permission:read"))],
    include_in_schema=False,
)
async def list_permissions(
    params: PageParams = Depends(),
    all: bool = Query(False),
    service: PermissionService = Depends(get_permission_service),
):
    if all:
        permissions = await service.list_permissions()
        result = PageResult(
            items=[PermissionRead.model_validate(item) for item in permissions],
            total=len(permissions),
            page=1,
            page_size=len(permissions),
        )
    else:
        permissions, total = await service.search_page(
            params.offset, params.page_size, params.keyword
        )
        result = PageResult(
            items=[PermissionRead.model_validate(item) for item in permissions],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )
    return ResponseSchema(data=result)


# POST	/api/v1/permissions	创建权限
@router.post(
    "",
    response_model=ResponseSchema[PermissionRead],
    summary="创建权限",
    dependencies=[Depends(require_permission("permission:create"))],
)
async def create_permission(
    data: PermissionCreate, svc: PermissionService = Depends(get_permission_service)
):
    perm = await svc.create_permission(data)
    return ResponseSchema(data=PermissionRead.model_validate(perm))


# PUT	/api/v1/permissions/{permission_id}	更新权限
@router.put(
    "/{permission_id}",
    response_model=ResponseSchema[PermissionRead],
    summary="更新权限",
    dependencies=[Depends(require_permission("permission:update"))],
)
async def update_permission(
    permission_id: int,
    data: PermissionUpdate,  # 前端提交的数据
    svc: PermissionService = Depends(get_permission_service),
):
    perm = await svc.update_permission(permission_id, data)
    return ResponseSchema(data=PermissionRead.model_validate(perm))


# DELETE	/api/v1/permissions/{permission_id}	删除权限
@router.delete(
    "/{permission_id}",
    response_model=ResponseSchema,
    summary="删除权限",
    dependencies=[Depends(require_permission("permission:delete"))],
)
async def delete_permission(
    permission_id: int, svc: PermissionService = Depends(get_permission_service)
):
    await svc.delete_permission(permission_id)
    return ResponseSchema(message="permission 删除成功")


audit_write_routes(router, "permission")


# GET	/api/v1/permissions/search	分页搜索权限
