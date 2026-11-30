from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import ResponseSchema
from src.core.deps import require_permission
from src.core.exceptions import BizException
from src.infra.database import after_commit, get_db
from src.infra.redis_cache import get_redis_client
from src.modules.audit.service import audit, audit_write_routes
from src.modules.model.model import LLMModel
from src.modules.system_settings.model import SystemSetting
from src.modules.system_settings.service import (
    SETTING_DEFINITIONS,
    get_effective_values,
    validate_settings,
)
from src.modules.user.model import User

router = APIRouter(prefix="/settings", tags=["系统配置"])


def _read(key, value):
    return {"key": key, "value": value, **SETTING_DEFINITIONS[key]}


@router.get("/public")
async def public_settings(
    db: AsyncSession = Depends(get_db), redis=Depends(get_redis_client)
):
    values = await get_effective_values(db, redis)
    return ResponseSchema(data={"site_name": values["site_name"]})


@router.get("", dependencies=[Depends(require_permission("system:read"))])
async def read_settings(
    db: AsyncSession = Depends(get_db), redis=Depends(get_redis_client)
):
    values = await get_effective_values(db, redis)
    return ResponseSchema(
        data={key: _read(key, value) for key, value in values.items()}
    )


@router.put("", dependencies=[Depends(require_permission("system:config"))])
async def write_settings(
    data: dict,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis_client),
    user: User = Depends(require_permission("system:config")),
):
    try:
        values = validate_settings(data)
    except ValueError as exc:
        raise BizException(code=400, message=str(exc)) from exc
    if "default_model_id" in values:
        if (
            values["default_model_id"] is not None
            and await db.get(
                LLMModel,
                values["default_model_id"],
            )
            is None
        ):
            raise BizException(code=400, message="默认模型不存在")

        await db.execute(
            update(LLMModel).values(is_default=False)
        )
        if values["default_model_id"] is not None:
            model = await db.get(LLMModel, values["default_model_id"])
            model.is_default = True
    await db.execute(delete(SystemSetting).where(SystemSetting.key == "default_model_id"))
    for key, value in values.items():
        if key == "default_model_id":
            continue
        row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if row is None:
            db.add(SystemSetting(key=key, value=value, updated_by=user.id))
        else:
            row.value = value
            row.updated_by = user.id
    after_commit(db, redis.delete, "system:settings:values")
    await db.commit()
    await audit(request, user, "config", "system", detail={"keys": list(values)})
    return ResponseSchema(data=await get_effective_values(db, redis))


audit_write_routes(router, "system")
