from typing import Literal

from pydantic import BaseModel, Field


class DatasourceWrite(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    host: str = Field(min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.:-]+$")
    port: int = Field(default=3306, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(default="", max_length=2000)
    status: Literal["enabled", "disabled"] = "enabled"


class DatasourceRead(DatasourceWrite):
    id: int
    created_by: str | None = None
    model_config = {"from_attributes": True}
