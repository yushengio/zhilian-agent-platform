from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ERR_PERM_NOT_FOUND, ERR_PERM_NOT_FOUND_MSG, BizException
from src.infra.database import after_commit
from src.modules.permission.model import Permission
from src.modules.permission.repository import PermissionRepository
from src.modules.permission.schema import PermissionCreate, PermissionUpdate


class PermissionService:
    def __init__(self, db: AsyncSession) -> None:
        self.repo = PermissionRepository(db)

    async def create_permission(self, data: PermissionCreate) -> Permission:
        # 1. 检查 code 是否已存在，已存在则抛 BizException
        perm = await self.repo.get_by_code(data.code)
        if perm:
            raise BizException(code=30001, message="权限码已存在")

        # 2. 创建 Permission 对象
        perm = Permission(code=data.code, name=data.name, description=data.description)
        # 3. 调用 repo.create() 保存； 数据库保存后，perm对象中还会有 id 字段
        await self.repo.create(perm)
        return perm

    async def get_permission(self, permission_id: int) -> Permission:
        # 查不到抛 BizException(code=404)
        perm = await self.repo.get_by_id(permission_id)
        if not perm:
            raise BizException(code=ERR_PERM_NOT_FOUND, message=ERR_PERM_NOT_FOUND_MSG)

        return perm

    async def list_permissions(self) -> list[Permission]:
        return list(
            (
                await self.repo.db.scalars(select(Permission).order_by(Permission.id))
            ).all()
        )

    async def update_permission(
        self, permission_id: int, data: PermissionUpdate
    ) -> Permission:
        # 1. 查找权限，不存在抛异常
        perm = await self.get_permission(permission_id)

        # 2. 只更新 data 中非 None 的字段
        if data.name:
            perm.name = data.name
        if data.description:
            perm.description = data.description

        # 3. 调用 repo.update()
        result = await self.repo.update(perm)
        await self._invalidate_users()
        return result

    async def delete_permission(self, permission_id: int) -> None:
        # # 1. 查找权限，不存在抛异常
        # perm = await self.get_permission(permission_id)
        #
        # # 2. 调用 repo.delete()
        # await self.repo.delete(perm)
        # 直接删除
        #
        await self.repo.delete_by_id(permission_id)
        await self._invalidate_users()

    async def _invalidate_users(self):
        from src.infra.redis_cache import get_redis_client
        from src.modules.user.model import User

        users = (await self.repo.db.scalars(select(User))).all()
        redis = await get_redis_client()
        if users:
            after_commit(self.repo.db, redis.delete, *(f"perm:user:{user.id}" for user in users))

    async def search_page(
        self, offset: int, limit: int, keyword: str | None
    ) -> tuple[list[Permission], int]:
        return await self.repo.search_page(offset, limit, keyword)
