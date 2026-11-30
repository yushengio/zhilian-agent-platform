import asyncio

from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.schema import AgentConfigSchema


def migrate_config(config: dict | None) -> dict:
    """把旧的嵌套配置或部分扁平配置补齐为当前结构。"""
    source = config or {}
    flat = {}
    model = source.get("model") or {}
    prompt = source.get("prompt") or {}
    rag = source.get("rag") or {}
    tools = source.get("tools") or {}
    advanced = source.get("advanced") or {}
    nested = any(
        key in source for key in ("model", "prompt", "rag", "tools", "advanced")
    )
    if nested:
        flat.update(
            {
                "temperature": model.get("temperature", 0.7),
                "max_tokens": model.get("max_tokens", model.get("maxTokens", 4096)),
                "top_p": model.get("top_p", model.get("topP", 1.0)),
                "system_prompt": prompt.get(
                    "system_prompt", prompt.get("systemPrompt", "")
                ),
                "prompt_id": prompt.get("prompt_id", prompt.get("promptTemplateId")),
                "rag_enabled": rag.get("rag_enabled", rag.get("enabled", False)),
                "knowledge_base_ids": rag.get(
                    "knowledge_base_ids", rag.get("knowledgeBaseIds", [])
                ),
                "retrieval_strategy": rag.get(
                    "retrieval_strategy", rag.get("retrievalStrategy", "hybrid")
                ),
                "top_k": rag.get("top_k", rag.get("topK", 5)),
                "similarity_threshold": rag.get(
                    "similarity_threshold", rag.get("similarityThreshold", 0.5)
                ),
                "tools_enabled": tools.get(
                    "tools_enabled", tools.get("enabled", False)
                ),
                "tool_ids": tools.get("tool_ids", tools.get("toolIds", [])),
                "welcome_message": advanced.get(
                    "welcome_message", advanced.get("welcomeMessage", "")
                ),
                "suggested_questions": advanced.get(
                    "suggested_questions", advanced.get("suggestedQuestions", [])
                ),
                "max_turns": advanced.get("max_turns", advanced.get("maxTurns", 20)),
                "timeout": advanced.get("timeout", 60),
            }
        )
    allowed = set(AgentConfigSchema.model_fields)
    # 混合格式迁移时，只用旧嵌套配置补缺省值；显式扁平字段优先。
    flat.update({key: value for key, value in source.items() if key in allowed})
    return AgentConfigSchema.model_validate(flat).model_dump()


async def migrate_agent_configs() -> tuple[int, int]:
    agent_count = version_count = 0
    async with AsyncSessionLocal() as session:
        async with session.begin():
            agents = (await session.scalars(select(Agent))).all()
            versions = (await session.scalars(select(AgentVersion))).all()
            for row in agents:
                value = migrate_config(row.config)
                if row.config != value:
                    row.config = value
                    agent_count += 1
            for row in versions:
                value = migrate_config(row.config)
                if row.config != value:
                    row.config = value
                    version_count += 1
    return agent_count, version_count


async def main() -> None:
    agents, versions = await migrate_agent_configs()
    print(f"迁移 Agent 配置: {agents}，Agent 版本配置: {versions}")


if __name__ == "__main__":
    asyncio.run(main())
