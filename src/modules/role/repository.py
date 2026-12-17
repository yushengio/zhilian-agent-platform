from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_repository import BaseRepository
from src.modules.role.model import Role


class RoleRepository(BaseRepository[Role]):
    SEARCH_FIELDS = ["name", "code"]

    def __init__(self, db: AsyncSession):
        super().__init__(Role, db)

    async def get_by_code(self, code: str) -> Role | None:
        # 根据 code 查询角色
        stmt = select(Role).where(Role.code == code)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_ids(self, ids: list[int]) -> list[Role]:
        # 根据 ID 列表批量查询角色
        # 用于用户分配角色时批量校验角色是否存在
        stmt = select(Role).where(Role.id.in_(ids))
        result = await self.db.execute(stmt)
        return result.scalars().all()

    # 分页搜索
    async def search_page(
        self, offset: int, limit: int, keyword: str | None
    ) -> tuple[list[Role], int]:
        return await self.get_page(offset, limit, keyword, self.SEARCH_FIELDS)
