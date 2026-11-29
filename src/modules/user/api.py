from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, require_permission
from src.core.deps import get_current_user as current_user_dependency
from src.core.exceptions import BizException
from src.infra.database import after_commit, get_db
from src.infra.redis_cache import get_redis_client
from src.modules.audit.service import audit, audit_write_routes
from src.modules.role.schema import RoleRead
from src.modules.user.model import User
from src.modules.user.schema import (
    UserAdminUpdate,
    UserAssignRoles,
    UserCreate,
    UserMeUpdate,
    UserPasswordUpdate,
    UserRead,
    UserWithRolesRead,
)
from src.modules.user.service import UserService
from src.utils.jwt_utils import oauth2_scheme, verify_jwt
from src.utils.password_utils import hash_password, verify_password

router = APIRouter(prefix="/users", tags=["User"])


# 依赖注入 UserService
def get_user_service(db: AsyncSession = Depends(get_db)) -> UserService:
    return UserService(db)


# POST /users
@router.post(
    "",
    response_model=ResponseSchema[UserRead],
    summary="创建用户",
    dependencies=[Depends(require_permission("user:create"))],
)
async def create_user(
    data: UserCreate,
    svc: UserService = Depends(get_user_service),
):
    # 由于返回的是 ORM 模型对象
    user = await svc.create_user(data)

    return ResponseSchema(data=UserRead.model_validate(user))


@router.get(
    "/search",
    response_model=ResponseSchema[PageResult[UserRead]],
    summary="分页搜索用户",
    dependencies=[Depends(require_permission("user:read"))],
)
async def list_search_results(
    svc: UserService = Depends(get_user_service), params: PageParams = Depends()
):
    """分页搜索权限"""
    users, total_count = await svc.search_page(
        params.offset, params.page_size, params.keyword
    )

    # 列表推导式
    users = [UserRead.model_validate(p) for p in users]
    page_result = PageResult(
        items=users,
        total=total_count,
        page=params.page,
        page_size=params.page_size,
    )
    return ResponseSchema(data=page_result)


@router.get(
    "/me",
    response_model=ResponseSchema[UserRead],
    summary="获取当前登录用户信息",
    dependencies=[Depends(current_user_dependency)],
)
async def get_current_user(current_user: User = Depends(current_user_dependency)):
    permissions = sorted(
        {p.code for role in current_user.roles for p in role.permissions}
    )
    return ResponseSchema(
        data={
            **UserRead.model_validate(current_user).model_dump(),
            "permissions": permissions,
        }
    )


@router.put("/me", response_model=ResponseSchema[UserRead])
async def update_me(
    data: UserMeUpdate,
    request: Request,
    user: User = Depends(current_user_dependency),
    svc: UserService = Depends(get_user_service),
):
    existing = await svc.repo.get_by_email(data.email)
    if existing and existing.id != user.id:
        raise BizException(code=400, message="邮箱已存在")
    user.email = data.email
    await svc.repo.update(user)
    await audit(
        request,
        user,
        "update",
        "user",
        resource_id=user.id,
        resource_name=user.username,
        detail={"fields": ["email"]},
    )
    return ResponseSchema(data=UserRead.model_validate(user))


@router.put("/me/password")
async def change_password(
    data: UserPasswordUpdate,
    request: Request,
    user: User = Depends(current_user_dependency),
    svc: UserService = Depends(get_user_service),
    token: str = Depends(oauth2_scheme),
    redis=Depends(get_redis_client),
):
    import re

    if not verify_password(data.old_password, user.hashed_password):
        raise BizException(code=400, message="旧密码错误")
    if (
        len(data.new_password) < 8
        or not re.search(r"[A-Za-z]", data.new_password)
        or not re.search(r"\d", data.new_password)
    ):
        raise BizException(code=400, message="新密码至少 8 位且包含字母和数字")
    verify_jwt(token)
    user.hashed_password = hash_password(data.new_password)
    user.password_version += 1
    await svc.repo.update(user)
    after_commit(svc.repo.db, redis.delete, f"perm:user:{user.id}")
    await audit(
        request,
        user,
        "update",
        "user",
        resource_id=user.id,
        resource_name=user.username,
        detail={"fields": ["password"]},
    )
    return ResponseSchema(message="密码已更新，请重新登录")


@router.put("/{user_id}", dependencies=[Depends(require_permission("user:update"))])
async def admin_update_user(
    user_id: int,
    data: UserAdminUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    svc: UserService = Depends(get_user_service),
    actor: User = Depends(current_user_dependency),
    redis=Depends(get_redis_client),
):
    user = await svc.get_user(user_id)
    values = data.model_dump(exclude_unset=True)
    if user.id == actor.id and values.get("is_active") is False:
        raise BizException(code=400, message="不能禁用当前登录账户")
    if values.get("email"):
        existing = await svc.repo.get_by_email(values["email"])
        if existing and existing.id != user.id:
            raise BizException(code=400, message="邮箱已存在")
    if values.get("is_active") is False and user.is_superuser:
        count = await db.scalar(
            select(func.count(User.id)).where(
                User.is_superuser.is_(True), User.is_active.is_(True)
            )
        )
        if count <= 1:
            raise BizException(code=400, message="不能禁用最后一个超级管理员")
    for key, value in values.items():
        setattr(user, key, value)
    if values.get("is_active") is False:
        user.password_version += 1
    await svc.repo.update(user)
    after_commit(svc.repo.db, redis.delete, f"perm:user:{user.id}")
    await audit(
        request,
        actor,
        "update",
        "user",
        resource_id=user.id,
        resource_name=user.username,
        detail={"fields": list(values)},
    )
    return ResponseSchema(data=UserRead.model_validate(user))


@router.post(
    "/{user_id}/reset-password",
    dependencies=[Depends(require_permission("user:update"))],
)
async def reset_user_password(
    user_id: int,
    request: Request,
    svc: UserService = Depends(get_user_service),
    actor: User = Depends(current_user_dependency),
    redis=Depends(get_redis_client),
):
    import secrets

    user = await svc.get_user(user_id)
    password = secrets.token_urlsafe(12) + "A1"
    user.hashed_password = hash_password(password)
    user.password_version += 1
    await svc.repo.update(user)
    after_commit(svc.repo.db, redis.delete, f"perm:user:{user.id}")
    await audit(
        request,
        actor,
        "update",
        "user",
        resource_id=user.id,
        resource_name=user.username,
        detail={"fields": ["password"]},
    )
    return ResponseSchema(data={"temporary_password": password})


@router.get(
    "/{user_id}",
    response_model=ResponseSchema[UserWithRolesRead],
    dependencies=[Depends(require_permission("user:read"))],
)
async def get_user(
    user_id: int,
    svc: UserService = Depends(get_user_service),
):
    user = await svc.get_user(user_id)
    return ResponseSchema(data=UserWithRolesRead.model_validate(user))


@router.get(
    "",
    response_model=ResponseSchema[PageResult[UserRead]],
    dependencies=[Depends(require_permission("user:read"))],
)
async def list_users(
    params: PageParams = Depends(),
    svc: UserService = Depends(get_user_service),
):
    users, total = await svc.search_page(
        params.offset, params.page_size, params.keyword
    )
    return ResponseSchema(
        data=PageResult(
            items=[UserRead.model_validate(user) for user in users],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )
    )


# PUT	/api/v1/users/{user_id}/roles	给用户分配角色
@router.put(
    "/{user_id}/roles",
    response_model=ResponseSchema[UserWithRolesRead],
    dependencies=[Depends(require_permission("user:assign-role"))],
)
async def user_assign_roles(
    user_id: int,
    roles: UserAssignRoles,
    svc: UserService = Depends(get_user_service),
):
    user = await svc.assign_roles(user_id, roles.role_ids)
    return ResponseSchema(data=UserWithRolesRead.model_validate(user))


# GET	/api/v1/users/{user_id}/roles	查看用户的角色列表
@router.get(
    "/{user_id}/roles",
    response_model=ResponseSchema[list[RoleRead]],
    dependencies=[Depends(require_permission("user:read"))],
)
async def get_user_roles_list(
    user_id: int,
    svc: UserService = Depends(get_user_service),
):
    user = await svc.get_user_with_roles(user_id)
    if user.roles:
        return ResponseSchema(data=[RoleRead.model_validate(r) for r in user.roles])
    return ResponseSchema(data=[])


@router.delete(
    "/{user_id}",
    response_model=ResponseSchema[bool],
    dependencies=[Depends(require_permission("user:delete"))],
)
async def delete_user(
    user_id: int,
    actor: User = Depends(current_user_dependency),
    svc: UserService = Depends(get_user_service),
):
    await svc.delete_user(user_id, actor.id)
    return ResponseSchema()


audit_write_routes(router, "user")
