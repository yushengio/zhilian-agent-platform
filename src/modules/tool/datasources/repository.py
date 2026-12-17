from sqlalchemy import func, select

from src.modules.tool.model import Tool

from .model import ToolDatasource


class DatasourceRepository:
    def __init__(self, db):
        self.db = db

    async def get(self, did, locked=False):
        stmt = (
            select(ToolDatasource)
            .where(ToolDatasource.id == did)
            .execution_options(populate_existing=True)
        )
        if locked:
            stmt = stmt.with_for_update()
        return await self.db.scalar(stmt)

    async def page(self, params):
        stmt = select(ToolDatasource)
        if params.keyword:
            stmt = stmt.where(ToolDatasource.name.contains(params.keyword))
        count = await self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        items = list(
            (
                await self.db.scalars(
                    stmt.order_by(ToolDatasource.id.desc())
                    .offset(params.offset)
                    .limit(params.page_size)
                )
            ).all()
        )
        return items, count

    async def referenced(self, did):
        return await self.db.scalar(
            select(Tool.id)
            .where(
                Tool.type == "db_query",
                func.json_extract(Tool.config, "$.datasource_id") == did,
            )
            .limit(1)
            .with_for_update()
        )
