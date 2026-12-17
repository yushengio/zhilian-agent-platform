from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_repository import BaseRepository
from src.modules.model.model import LLMModel
from src.modules.provider.model import ModelProvider


class ProviderRepository(BaseRepository[ModelProvider]):
    """搜索字段：按名称或类型搜索"""

    SEARCH_FIELDS = ["name", "type"]

    def __init__(self, db: AsyncSession):
        super().__init__(ModelProvider, db)

    async def get_by_name(self, name: str) -> ModelProvider | None:
        """按名称查找供应商（用于创建时去重）"""
        stmt = select(ModelProvider).where(ModelProvider.name == name)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def search_page(
        self, offset: int, limit: int, keyword: str | None
    ) -> tuple[list[ModelProvider], int]:
        """分页 + 搜索（调用 BaseRepository.get_page）"""
        return await self.get_page(
            offset=offset,
            limit=limit,
            keyword=keyword,
            search_fields=self.SEARCH_FIELDS,
        )

    async def search_page_with_model_count(
        self, offset: int, limit: int, keyword: str | None
    ) -> tuple[list[tuple[ModelProvider, int]], int]:
        counts = (
            select(
                LLMModel.provider_id.label("provider_id"),
                func.count(LLMModel.id).label("model_count"),
            )
            .group_by(LLMModel.provider_id)
            .subquery()
        )
        stmt = select(ModelProvider, func.coalesce(counts.c.model_count, 0)).outerjoin(
            counts, counts.c.provider_id == ModelProvider.id
        )
        if keyword:
            stmt = stmt.where(
                or_(
                    ModelProvider.name.like(f"%{keyword}%"),
                    ModelProvider.type.like(f"%{keyword}%"),
                )
            )
        total = await self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        result = await self.db.execute(
            stmt.order_by(ModelProvider.id).offset(offset).limit(limit)
        )
        return [(provider, int(count)) for provider, count in result.all()], int(
            total or 0
        )

    async def get_model_count(self, provider_id: int) -> int:
        return int(
            await self.db.scalar(
                select(func.count(LLMModel.id)).where(
                    LLMModel.provider_id == provider_id
                )
            )
            or 0
        )
