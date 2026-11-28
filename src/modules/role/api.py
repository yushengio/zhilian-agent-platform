from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, get_current_user, require_permission
from src.infra.database import get_db
from src.modules.audit.service import audit, audit_write_routes
from src.modules.permission.schema import PermissionRead
from src.modules.role.schema import (
    RoleAssignPermissions,
    RoleCreate,
    RoleRead,
    RoleUpdate,
)
from src.modules.role.service import RoleService
from src.modules.user.model import User

router = APIRouter(prefix="/roles", tags=["角色"])


# 核心就看
## 1. 依赖注入：定义 RoleService 实例的创建，需要 AsyncSession 依赖
## 2. 参数位置注入： 使用 Depends 注入 Service依赖
## 3. api 调用 service 甩锅式敲代码； api接受请求，交给service处理返回业务数据，api把业务数据封装为前端要用的schema
def get_role_service(db: AsyncSession = Depends(get_db)) -> RoleService:
    return RoleService(db)


@router.get(
    "/search",
    response_model=ResponseSchema[PageResult[RoleRead]],
    summary="分页搜索角色",
    dependencies=[Depends(require_permission("role:read"))],
)
async def list_search_results(
    svc: RoleService = Depends(get_role_service), params: PageParams = Depends()
):
    """分页搜索权限"""
    roles, total_count = await svc.search_page(
        params.offset, params.page_size, params.keyword
    )

    # 列表推导式
    roles = [RoleRead.model_validate(p) for p in roles]

    return ResponseSchema(
        data=PageResult(
            items=roles,
            total=total_count,
            page=params.page,
            page_size=params.page_size,
        )
    )


# POST  /api/v1/roles   创建角色
@router.post(
    "",
    response_model=ResponseSchema[RoleRead],
    dependencies=[Depends(require_permission("role:create"))],
)
async def create_role(
    role: RoleCreate,
    request: Request,
    service: RoleService = Depends(get_role_service),
    user: User = Depends(get_current_user),
):
    data = await service.create_role(role)
    await audit(
        request,
        user,
        "create",
        "role",
        resource_id=data.id,
        resource_name=data.name,
        detail={"fields": ["code", "name", "description"]},
    )
    return ResponseSchema[RoleRead](data=RoleRead.model_validate(data))


# GET   /api/v1/roles/{role_id} 角色详情（含权限列表）
@router.get(
    "/{role_id}",
    response_model=ResponseSchema[RoleRead],
    dependencies=[Depends(require_permission("role:read"))],
)
async def get_role(role_id: int, service: RoleService = Depends(get_role_service)):
    data = await service.get_role(role_id)
    permissions = [PermissionRead.model_validate(p) for p in data.permissions]

    rd = RoleRead.model_validate(data)
    rd.permissions = permissions
    return ResponseSchema[RoleRead](data=rd)


# GET   /api/v1/roles   角色列表
@router.get(
    "",
    response_model=ResponseSchema[PageResult[RoleRead]],
    dependencies=[Depends(require_permission("role:read"))],
)
@router.get(
    "/",
    response_model=ResponseSchema[PageResult[RoleRead]],
    dependencies=[Depends(require_permission("role:read"))],
    include_in_schema=False,
)
async def get_roles(
    params: PageParams = Depends(),
    all: bool = Query(False),
    service: RoleService = Depends(get_role_service),
):
    if all:
        roles = await service.list_roles()
        result = PageResult(
            items=[RoleRead.model_validate(role) for role in roles],
            total=len(roles),
            page=1,
            page_size=len(roles),
        )
    else:
        roles, total = await service.search_page(
            params.offset, params.page_size, params.keyword
        )
        result = PageResult(
            items=[RoleRead.model_validate(role) for role in roles],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )
    return ResponseSchema[PageResult[RoleRead]](data=result)


# PUT   /api/v1/roles/{role_id} 更新角色
@router.put(
    "/{role_id}",
    response_model=ResponseSchema[RoleRead],
    dependencies=[Depends(require_permission("role:update"))],
)
async def update_role(
    role_id: int,
    role: RoleUpdate,
    request: Request,
    service: RoleService = Depends(get_role_service),
    user: User = Depends(get_current_user),
):
    data = await service.update_role(role_id, role)
    await audit(
        request,
        user,
        "update",
        "role",
        resource_id=data.id,
        resource_name=data.name,
        detail={
            "fields": [
                key
                for key, value in role.model_dump(exclude_unset=True).items()
                if value is not None
            ]
        },
    )
    return ResponseSchema[RoleRead](data=RoleRead.model_validate(data))


# DELETE    /api/v1/roles/{role_id} 删除角色
@router.delete(
    "/{role_id}",
    response_model=ResponseSchema[None],
    dependencies=[Depends(require_permission("role:delete"))],
)
async def delete_role(
    role_id: int,
    request: Request,
    service: RoleService = Depends(get_role_service),
    user: User = Depends(get_current_user),
):
    existing = await service.get_role(role_id)
    await service.delete_role(role_id)
    await audit(
        request,
        user,
        "delete",
        "role",
        resource_id=role_id,
        resource_name=existing.name,
    )
    return ResponseSchema[None](data=None)


# PUT   /api/v1/roles/{role_id}/permissions 给角色分配权限
@router.put(
    "/{role_id}/permissions",
    response_model=ResponseSchema[RoleRead],
    dependencies=[Depends(require_permission("role:assign-permission"))],
)
async def update_role_permissions(
    role_id: int,
    role_permissions: RoleAssignPermissions,
    request: Request,
    service: RoleService = Depends(get_role_service),
    user: User = Depends(get_current_user),
):
    data = await service.assign_permissions(role_id, role_permissions.permission_ids)
    await audit(
        request,
        user,
        "assign",
        "role",
        resource_id=role_id,
        resource_name=data.name,
        detail={"fields": ["permission_ids"]},
    )
    return ResponseSchema[RoleRead](data=RoleRead.model_validate(data))


audit_write_routes(router, "role")
