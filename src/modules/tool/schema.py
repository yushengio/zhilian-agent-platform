from typing import Any, Literal

from pydantic import BaseModel, Field


class FunctionDefinitionSchema(BaseModel):
    """OpenAI Function Calling 格式。"""

    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    description: str = Field(min_length=1)
    parameters: dict

    model_config = {"extra": "forbid"}


class ToolCreate(BaseModel):
    name: str
    description: str | None = None
    type: Literal["http_api", "builtin", "db_query"]
    config: dict | None = None
    function_definition: FunctionDefinitionSchema | None = None


class ToolUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    config: dict | None = None
    function_definition: FunctionDefinitionSchema | None = None
    status: Literal["enabled", "disabled"] | None = None


class ToolRead(BaseModel):
    id: int
    name: str
    description: str | None
    type: str
    status: str
    config: dict | None
    function_definition: dict | None
    call_count_7d: int
    success_rate: float
    avg_latency: int
    created_by: str | None


class ToolTestRequest(BaseModel):
    input: dict


class ToolTestResponse(BaseModel):
    success: bool
    output: Any = None
    error: str | None = None
    latency_ms: int = 0
