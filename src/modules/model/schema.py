from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from src.modules.model.capabilities import normalize_capabilities

ModelName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Price = Annotated[
    Decimal, Field(ge=0, max_digits=10, decimal_places=6, allow_inf_nan=False)
]
Currency = Literal["CNY", "USD", "EUR", "GBP", "JPY", "HKD", "AUD", "CAD", "CHF", "SGD"]


class CapabilitySchema(BaseModel):
    @field_validator("capabilities", check_fields=False)
    @classmethod
    def canonical_capabilities(cls, value):
        return normalize_capabilities(value) if value is not None else None


class ModelCreate(CapabilitySchema):
    name: ModelName
    model_id: ModelName
    provider_id: int = Field(gt=0)
    capabilities: list[str] = []
    context_length: int = 4096
    input_price: Price = Decimal("0")
    output_price: Price = Decimal("0")
    currency: Currency = "USD"
    is_default: bool = False
    description: str | None = None


class ModelUpdate(CapabilitySchema):
    name: ModelName | None = None
    model_id: ModelName | None = None
    provider_id: int | None = Field(default=None, gt=0)
    capabilities: list[str] | None = None
    context_length: int | None = None
    status: str | None = None
    input_price: Price | None = None
    output_price: Price | None = None
    currency: Currency | None = None
    is_default: bool | None = None
    description: str | None = None


class ModelRead(CapabilitySchema):
    id: int
    name: str
    model_id: str
    provider_id: int
    provider_name: str = ""  # 从关联对象中取
    capabilities: list[str] = []  # 从逗号分隔字符串转换
    context_length: int
    status: str
    input_price: float
    output_price: float
    currency: str
    is_default: bool
    description: str | None

    model_config = {"from_attributes": True}
