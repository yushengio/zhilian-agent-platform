from sqlalchemy import select

from src.core.config import get_settings
from src.modules.system_settings.model import SystemSetting

SETTING_DEFINITIONS = {
    "chat_rate_limit_per_minute": {
        "type": "integer", "default": 20, "minimum": 1, "maximum": 1000,
        "description": "每用户每分钟内部对话请求上限",
    },
    "site_name": {
        "type": "string",
        "default": "辰光Agent平台",
        "min_length": 1,
        "max_length": 80,
        "description": "登录页与顶栏显示名称",
    },
    "monthly_budget_cny": {
        "type": "number",
        "default": None,
        "minimum": 0,
        "maximum": 100000000,
        "description": "月度费用预算（人民币）",
    },
    "default_model_id": {
        "type": "integer_or_null",
        "default": None,
        "minimum": 1,
        "description": "默认模型 ID",
    },
    "login_max_failures": {
        "type": "integer",
        "default": 5,
        "minimum": 1,
        "maximum": 20,
        "description": "登录失败锁定阈值",
    },
    "login_lock_minutes": {
        "type": "integer",
        "default": 15,
        "minimum": 1,
        "maximum": 1440,
        "description": "登录锁定分钟数",
    },
    "jwt_expire_minutes": {
        "type": "integer",
        "default": 30,
        "minimum": 1,
        "maximum": 10080,
        "description": "JWT 有效分钟数",
    },
    "kb_max_file_mb": {
        "type": "integer",
        "default": 20,
        "minimum": 1,
        "maximum": 1024,
        "description": "知识库文件大小限制",
    },
    "audit_retention_days": {
        "type": "integer",
        "default": 180,
        "minimum": 1,
        "maximum": 3650,
        "description": "审计日志保留天数",
    },
}


def get_default_values():
    settings = get_settings()
    return {
        **{key: item["default"] for key, item in SETTING_DEFINITIONS.items()},
        "monthly_budget_cny": settings.MONTHLY_BUDGET_CNY,
        "jwt_expire_minutes": settings.JWT_EXPIRE_MINUTES,
        "kb_max_file_mb": settings.KB_MAX_FILE_MB,
        "audit_retention_days": settings.AUDIT_RETENTION_DAYS,
    }


def validate_settings(values: dict) -> dict:
    result = {}
    for key, value in values.items():
        definition = SETTING_DEFINITIONS.get(key)
        if definition is None:
            raise ValueError(f"不允许修改配置项: {key}")
        kind = definition["type"]
        if kind == "string":
            if (
                not isinstance(value, str)
                or not definition["min_length"]
                <= len(value)
                <= definition["max_length"]
            ):
                raise ValueError(f"{key} 长度无效")
        elif kind == "integer_or_null" and value is None:
            pass
        elif kind in {"integer", "integer_or_null"}:
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < definition["minimum"]
                or value > definition.get("maximum", float("inf"))
            ):
                raise ValueError(f"{key} 超出允许范围")
        elif kind == "number":
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value < definition["minimum"]
                or value > definition.get("maximum", float("inf"))
            ):
                raise ValueError(f"{key} 超出允许范围")
        result[key] = value
    return result


async def get_effective_values(db, redis=None):
    import json

    from src.infra.redis_cache import get_redis_client
    from src.modules.model.model import LLMModel

    if redis is None:
        redis = await get_redis_client()
    cache_key = "system:settings:values"
    cached = await redis.get(cache_key)
    if cached:
        values = {**get_default_values(), **json.loads(cached)}
    else:
        rows = (await db.scalars(select(SystemSetting))).all()
        values = get_default_values()
        values.update({row.key: row.value for row in rows if row.key != "default_model_id"})
        await redis.set(cache_key, json.dumps(values, ensure_ascii=False), ex=60)
    # 默认模型只有一个真源；不让配置缓存与模型管理页面各维护一份。
    values["default_model_id"] = await db.scalar(
        select(LLMModel.id)
        .where(LLMModel.is_default.is_(True))
        .order_by(LLMModel.id)
        .limit(1)
    )
    return values


async def get_setting_value(db, key: str, default=None, redis=None):
    values = await get_effective_values(db, redis)
    return values.get(key, default)
