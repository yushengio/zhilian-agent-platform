from fastapi import APIRouter, Depends

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, require_permission
from src.infra.database import get_db
from src.modules.audit.service import audit_write_routes

from .schema import DatasourceRead, DatasourceWrite
from .service import DatasourceService

router = APIRouter(prefix="/tool-datasources", tags=["工具数据源"])


def service(db=Depends(get_db)):
    return DatasourceService(db)


@router.get(
    "",
    response_model=ResponseSchema[PageResult[DatasourceRead]],
    dependencies=[Depends(require_permission("datasource:read"))],
)
async def page(params: PageParams = Depends(), svc=Depends(service)):
    return ResponseSchema(data=await svc.page(params))


@router.get(
    "/{did}",
    response_model=ResponseSchema[DatasourceRead],
    dependencies=[Depends(require_permission("datasource:read"))],
)
async def get(did: int, svc=Depends(service)):
    return ResponseSchema(data=svc.read(await svc.require(did)))


@router.post("", response_model=ResponseSchema[DatasourceRead])
async def create(
    data: DatasourceWrite,
    user=Depends(require_permission("datasource:create")),
    svc=Depends(service),
):
    result = await svc.save(data)
    item = await svc.require(result.id)
    item.created_by = user.username
    return ResponseSchema(data=svc.read(item))


@router.put(
    "/{did}",
    response_model=ResponseSchema[DatasourceRead],
    dependencies=[Depends(require_permission("datasource:update"))],
)
async def update(did: int, data: DatasourceWrite, svc=Depends(service)):
    return ResponseSchema(data=await svc.save(data, did))


@router.delete(
    "/{did}", dependencies=[Depends(require_permission("datasource:delete"))]
)
async def delete(did: int, svc=Depends(service)):
    await svc.delete(did)
    return ResponseSchema()


@router.post(
    "/{did}/test", dependencies=[Depends(require_permission("datasource:test"))]
)
async def test(did: int, svc=Depends(service)):
    return ResponseSchema(data=await svc.test(did))


audit_write_routes(router, "datasource")
