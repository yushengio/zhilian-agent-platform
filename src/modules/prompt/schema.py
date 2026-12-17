from typing import Literal

from pydantic import BaseModel, Field, model_validator

from src.core.base_schema import UtcDateTime


class PromptVariableSchema(BaseModel):
    """Prompt 变量定义"""

    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    type: Literal["string", "number", "boolean", "text"] = "string"
    description: str = ""
    default_value: str | None = Field(default=None, max_length=2000)
    required: bool = True


class PromptCreate(BaseModel):
    name: str
    description: str | None = None
    category: str = "general"
    tags: list[str] = []
    content: str
    variables: list[PromptVariableSchema] = []


class PromptUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    content: str | None = None
    variables: list[PromptVariableSchema] | None = None


class PromptRead(BaseModel):
    id: int
    name: str
    description: str | None
    category: str
    tags: list[str]
    content: str
    variables: list[PromptVariableSchema]
    version: str
    status: str
    created_by: str | None

    model_config = {"from_attributes": True}


class PromptVersionRead(BaseModel):
    id: int
    prompt_id: int
    version: str
    content: str
    changelog: str | None
    is_current: bool
    published_by: str | None
    published_at: UtcDateTime | None

    model_config = {"from_attributes": True}


class PublishRequest(BaseModel):
    """发布请求"""

    changelog: str = ""


class RollbackRequest(BaseModel):
    """回滚请求"""

    version_id: int | None = None
    version: str | None = None

    @model_validator(mode="after")
    def require_one_version_selector(self):
        if (self.version_id is None) == (self.version is None):
            raise ValueError("version_id 和 version 必须且只能提供一个")
        return self
