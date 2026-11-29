import json

from sqlalchemy import BigInteger, cast, func, or_, select

from src.core.exceptions import BizException
from src.modules.agent.model import Agent, AgentVersion
from src.modules.model.model import LLMModel


async def reject_referenced_resource(db, kind: str, resource_id: int):
    if kind in {"model", "provider"}:
        models = (
            [resource_id]
            if kind == "model"
            else select(LLMModel.id).where(LLMModel.provider_id == resource_id)
        )
        published = select(AgentVersion.agent_id).where(
            AgentVersion.is_current.is_(True),
            cast(func.json_unquote(func.json_extract(AgentVersion.config, "$._model_snapshot.model_id")), BigInteger).in_(models),
        )
        condition = or_(Agent.model_id.in_(models), Agent.id.in_(published))
    else:
        path = {
            "knowledge": "$.knowledge_base_ids",
            "tool": "$.tool_ids",
            "prompt": "$.prompt_id",
        }[kind]
        # 同时保护草稿和当前发布版本；仅历史归档版本不阻止资源清理。
        draft = func.json_contains(Agent.config, json.dumps(resource_id), path) == 1
        published = select(AgentVersion.agent_id).where(
            AgentVersion.is_current.is_(True),
            func.json_contains(AgentVersion.config, json.dumps(resource_id), path) == 1,
        )
        condition = or_(draft, Agent.id.in_(published))
    names = (
        await db.scalars(
            select(Agent.name).where(condition).order_by(Agent.id).limit(5)
        )
    ).all()
    if names:
        raise BizException(
            code=409,
            message="资源正被以下 Agent 引用，请先解除关联：" + "、".join(names),
        )
