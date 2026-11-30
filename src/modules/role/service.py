from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BizException
from src.infra.database import after_commit
from src.modules.permission.repository import PermissionRepository
from src.modules.role.model import Role
from src.modules.role.repository import RoleRepository
from src.modules.role.schema import RoleCreate, RoleUpdate


class RoleService:
    def __init__(self, db: AsyncSession):
        self.repo = RoleRepository(db)
        self.permission_repo = PermissionRepository(db)

    async def create_role(self, data: RoleCreate) -> Role:
        # 检查 code 是否已存在
        role = await self.repo.get_by_code(data.code)
        if role:
            raise BizException(f"角色 {data.code}-{data.name} 已经存在")

        role = Role(**data.model_dump())
        role = await self.repo.create(role)
        return role

    async def get_role(self, role_id: int) -> Role:
        # 查不到抛异常
        role = await self.repo.get_by_id(role_id)
        if not role:
            raise BizException(f"角色 {role_id} 不存在")
        return role

    async def list_roles(self) -> list[Role]:
        return list((await self.repo.db.scalars(select(Role).order_by(Role.id))).all())

    async def update_role(self, role_id: int, data: RoleUpdate) -> Role:
        # 查不到抛异常
        role = await self.get_role(role_id)
        if not role:
            raise BizException(f"角色 {role_id} 不存在")
        role.name = data.name or role.name
        role.description = data.description or role.description
        role = await self.repo.update(role)
        await self._clear_role_users(role_id)
        return role

    async def delete_role(self, role_id: int) -> None:
        await self._clear_role_users(role_id)
        await self.repo.delete_by_id(role_id)
        return None

    async def assign_permissions(self, role_id: int, permission_ids: list[int]) -> Role:
        # 这是本节的重点方法！
        # 1. 查找角色，不存在抛异常
        role = await self.get_role(role_id)
        if not role:
            raise BizException(f"角色 {role_id} 不存在")
        # 2. 根据 permission_ids 批量查询 Permission 对象
        permission_list = await self.permission_repo.get_by_ids(permission_ids)

        # 3. 校验：如果查到的数量 != 传入的数量，说明有无效 ID，抛异常
        if len(permission_list) != len(permission_ids):
            raise BizException("权限 ID 列表中包含无效 ID")

        # 4. 直接替换角色的权限列表：role.permissions = permission_list
        role.permissions = permission_list

        # 5. flush + refresh
        await self.repo.update(role)
        await self._clear_role_users(role_id)
        # 6. 返回更新后的 role（会自动带上新的 permissions）
        return role

    async def _clear_role_users(self, role_id: int):
        from src.infra.redis_cache import get_redis_client
        from src.modules.user.model import User

        users = (
            await self.repo.db.scalars(
                select(User).where(User.roles.any(Role.id == role_id))
            )
        ).all()
        redis = await get_redis_client()
        if users:
            after_commit(self.repo.db, redis.delete, *(f"perm:user:{user.id}" for user in users))

    async def search_page(
        self, offset: int, limit: int, keyword: str | None
    ) -> tuple[list[Role], int]:
        return await self.repo.search_page(offset, limit, keyword)
