from datetime import datetime, timezone
from typing import Annotated, Generic, Optional, TypeVar

from pydantic import BaseModel, PlainSerializer, field_serializer

T = TypeVar("T")


def _serialize_utc_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


UtcDateTime = Annotated[
    datetime,
    PlainSerializer(_serialize_utc_datetime, return_type=str, when_used="json"),
]


def serialize_utc_values(value, field=None):
    """所有响应共用 UTC 序列化，覆盖手工字典、嵌套 schema 和 trace 时间。"""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    if isinstance(value, datetime):
        return _serialize_utc_datetime(value)
    if isinstance(value, dict):
        return {key: serialize_utc_values(child, key) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize_utc_values(child) for child in value]
    if isinstance(value, str) and field in {"timestamp", "started_at", "ended_at"}:
        try:
            return _serialize_utc_datetime(datetime.fromisoformat(value))
        except ValueError:
            return value
    return value


class ResponseSchema(BaseModel, Generic[T]):
    code: int = 200
    message: str = "success"
    data: Optional[T] = None

    @field_serializer("data", when_used="json")
    def serialize_data(self, value):
        return serialize_utc_values(value)


class PageResult(BaseModel, Generic[T]):
    """分页结果包装"""

    items: list[T] = []
    total: int = 0
    page: int = 1
    page_size: int = 20
