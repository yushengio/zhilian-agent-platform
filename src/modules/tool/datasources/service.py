from sqlalchemy import select

from src.core.base_schema import PageResult
from src.core.exceptions import BizException
from src.utils.crypto_utils import encrypt

from .model import ToolDatasource
from .repository import DatasourceRepository
from .schema import DatasourceRead
from .security import validate_address


class DatasourceService:
    def __init__(self, db):
        self.db = db
        self.repo = DatasourceRepository(db)

    @staticmethod
    def read(item):
        values = {name: getattr(item, name) for name in DatasourceRead.model_fields}
        values["password"] = "******" if item.password else ""
        return DatasourceRead.model_validate(values)

    async def require(self, did, locked=False):
        item = await self.repo.get(did, locked)
        if item is None:
            raise BizException(code=44101, message="数据源不存在")
        return item

    async def page(self, params):
        items, total = await self.repo.page(params)
        return PageResult(
            items=[self.read(i) for i in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def save(self, data, did=None):
        item = await self.require(did, True) if did is not None else None
        if await self.db.scalar(
            select(ToolDatasource.id).where(
                ToolDatasource.name == data.name, ToolDatasource.id != (did or 0)
            )
        ):
            raise BizException(code=44102, message="数据源名称已存在")
        try:
            await validate_address(data.host, data.port, data.database)
        except ValueError as exc:
            raise BizException(code=44103, message=str(exc)) from None
        values = data.model_dump()
        if data.password == "******":
            if item is None or not item.password:
                raise BizException(code=44103, message="没有可保留的旧密码")

            def identity(v):
                return (v.host.lower().rstrip("."), v.port, v.database, v.username)

            if identity(item) != identity(data):
                raise BizException(code=44103, message="连接身份变化，请重新填写密码")
            values["password"] = item.password
        else:
            values["password"] = encrypt(data.password) if data.password else ""
        if item is None:
            item = ToolDatasource(**values)
            self.db.add(item)
        else:
            for key, value in values.items():
                setattr(item, key, value)
        await self.db.flush()
        return self.read(item)

    async def delete(self, did):
        item = await self.require(did, True)
        if await self.repo.referenced(did):
            raise BizException(code=409, message="数据源被工具引用，不能删除")
        await self.db.delete(item)

    async def test(self, did):
        from src.modules.tool.db_query import run_query

        item = await self.require(did)
        try:
            await run_query(item, "SELECT 1 AS ok", {}, 1, 3000)
            return {"success": True, "message": "只读连接测试成功"}
        except Exception:
            return {
                "success": False,
                "message": "连接测试失败，请检查地址、凭据或只读权限",
            }
