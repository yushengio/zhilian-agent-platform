from typing import Literal

from pydantic import BaseModel, Field, model_validator

from src.core.base_schema import UtcDateTime
from src.modules.agent.variables import RequestVariables
from src.modules.prompt.schema import PromptVariableSchema


class AgentConfigSchema(BaseModel):
    """与前端一致的扁平 Agent 配置。"""

    system_prompt: str = Field(default="", max_length=20000)
    prompt_id: int | None = None
    variables: list[PromptVariableSchema] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def unique_variables(self):
        if len({v.name for v in self.variables}) != len(self.variables):
            raise ValueError("变量名不能重复")
        return self
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=4096, ge=1, le=32768)
    top_p: float = Field(default=1.0, ge=0, le=1)
    rag_enabled: bool = False
    knowledge_base_ids: list[int] = Field(default_factory=list, max_length=10)
    retrieval_strategy: Literal["vector", "fulltext", "hybrid"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(default=0.5, ge=0, le=1)
    tools_enabled: bool = False
    tool_ids: list[int] = Field(default_factory=list, max_length=20)
    welcome_message: str = Field(default="", max_length=1000)
    suggested_questions: list[str] = Field(default_factory=list, max_length=5)
    max_turns: int = Field(default=20, ge=1, le=100)
    timeout: int = Field(default=60, ge=5, le=300)

    model_config = {"extra": "forbid"}


class AgentCreate(BaseModel):
    name: str
    description: str | None = None
    type: str
    model_id: int | None = None
    config: AgentConfigSchema | None = None


class AgentUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    type: str | None = None
    model_id: int | None = None
    config: AgentConfigSchema | None = None


class AgentRead(BaseModel):
    id: int
    name: str
    description: str | None
    type: str
    status: str
    model_id: int | None
    config: dict | None
    success_rate: float
    call_count_7d: int
    version: str
    created_by: str | None
    created_at: UtcDateTime
    updated_at: UtcDateTime

    model_config = {"from_attributes": True}


class AgentVersionRead(BaseModel):
    id: int
    agent_id: int
    version: str
    config: dict | None
    model_id: int | None = None
    model_selection_source: str = "legacy_unknown"
    changelog: str | None
    is_current: bool
    published_by: str | None
    published_at: UtcDateTime | None

    model_config = {"from_attributes": True}


class PublishRequest(BaseModel):
    changelog: str = ""


class RollbackRequest(BaseModel):
    version_id: int | None = None
    version: str | None = None

    @model_validator(mode="after")
    def require_one_version_selector(self):
        if (self.version_id is None) == (self.version is None):
            raise ValueError("version_id 和 version 必须且只能提供一个")
        return self


class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    use_draft: bool = True
    variables: RequestVariables | None = None
