from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult
from src.core.deps import PageParams
from src.core.exceptions import BizException
from src.core.version_utils import next_version
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.repository import AgentRepository, AgentVersionRepository
from src.modules.agent.schema import (
    AgentConfigSchema,
    AgentCreate,
    AgentRead,
    AgentUpdate,
    AgentVersionRead,
    PublishRequest,
    RollbackRequest,
)
from src.modules.agent.version_snapshot import (
    MODEL_SNAPSHOT_KEY,
    read_snapshot,
    snapshot_config,
)
from src.modules.conversation.model import Conversation, Message
from src.modules.knowledge.model import KnowledgeBase
from src.modules.model.model import LLMModel
from src.modules.prompt.model import Prompt
from src.modules.tool.model import Tool


class AgentService:
    def __init__(self, db: AsyncSession):
        self.repo = AgentRepository(db)
        self.version_repo = AgentVersionRepository(db)

    async def _locked_agent(self, agent_id: int):
        agent = await self.repo.db.scalar(
            select(Agent)
            .where(Agent.id == agent_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if agent is None:
            raise BizException(code=45001, message="Agent 不存在")
        return agent

    async def _capture_legacy_models(self, agent):
        versions = await self.version_repo.get_versions_by_agent(
            agent.id, for_update=True
        )
        for version in versions:
            if MODEL_SNAPSHOT_KEY not in (version.config or {}):
                # 只能证明当前关联，明确标记来源，不伪造原发布时间的模型事实。
                version.config = snapshot_config(
                    version.config, agent.model_id, source="legacy_current"
                )
        return versions

    async def _to_read(self, agent: Agent) -> AgentRead:
        since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=7)
        calls, successes = (
            await self.repo.db.execute(
                select(
                    func.count(Message.id),
                    func.coalesce(
                        func.sum(case((Message.status == "success", 1), else_=0)), 0
                    ),
                )
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.agent_id == agent.id,
                    Message.role == "assistant",
                    Message.created_at >= since,
                )
            )
        ).one()
        return AgentRead(
            id=agent.id,
            name=agent.name,
            description=agent.description,
            type=agent.type,
            status=agent.status,
            model_id=agent.model_id,
            config=AgentConfigSchema.model_validate(agent.config or {}).model_dump(),
            success_rate=round(float(successes) * 100 / calls, 2) if calls else 0,
            call_count_7d=int(calls),
            version=agent.version,
            created_by=agent.created_by,
            created_at=agent.created_at,
            updated_at=agent.updated_at,
        )

    # ===== CRUD =====

    async def create_agent(
        self, data: AgentCreate, current_user: str = None
    ) -> AgentRead:
        config = data.config or AgentConfigSchema()
        await self._validate_references(config, data.model_id)
        agent = Agent(
            name=data.name,
            description=data.description,
            type=data.type,
            model_id=data.model_id,
            config=config.model_dump(),
            status="draft",
            version="v0.1",
            created_by=current_user,
        )
        agent = await self.repo.create(agent)
        return await self._to_read(agent)

    async def _validate_references(
        self, config: AgentConfigSchema | None, model_id: int | None
    ) -> None:
        if (
            model_id is not None
            and await self.repo.db.scalar(
                select(LLMModel.id)
                .where(LLMModel.id == model_id)
                .with_for_update(read=True)
            )
            is None
        ):
            raise BizException(code=45005, message=f"模型 ID 不存在: {model_id}")
        if config is None:
            return
        references = (
            (KnowledgeBase, config.knowledge_base_ids, "知识库"),
            (Tool, config.tool_ids, "工具"),
        )
        for model, ids, label in references:
            if not ids:
                continue
            found = set(
                (
                    await self.repo.db.scalars(
                        select(model.id)
                        .where(model.id.in_(ids))
                        .order_by(model.id)
                        .with_for_update(read=True)
                    )
                ).all()
            )
            missing = next((item_id for item_id in ids if item_id not in found), None)
            if missing is not None:
                raise BizException(code=45005, message=f"{label} ID 不存在: {missing}")
        if (
            config.prompt_id is not None
            and await self.repo.db.scalar(
                select(Prompt.id)
                .where(Prompt.id == config.prompt_id)
                .with_for_update(read=True)
            )
            is None
        ):
            raise BizException(
                code=45005, message=f"Prompt ID 不存在: {config.prompt_id}"
            )

    async def get_agent(self, agent_id: int) -> AgentRead:
        agent = await self.repo.get_by_id(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")
        return await self._to_read(agent)

    async def list_agents(self, params: PageParams) -> PageResult[AgentRead]:
        """分页查询 Agent 列表"""
        items, total = await self.repo.search_page(
            offset=params.offset,
            limit=params.page_size,
            keyword=params.keyword,
        )
        return PageResult(
            items=[await self._to_read(a) for a in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def update_agent(self, agent_id: int, data: AgentUpdate) -> AgentRead:
        agent = await self._locked_agent(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")

        await self._validate_references(
            data.config,
            data.model_id if "model_id" in data.model_fields_set else agent.model_id,
        )
        if "model_id" in data.model_fields_set and data.model_id != agent.model_id:
            await self._capture_legacy_models(agent)
        if data.name is not None:
            agent.name = data.name
        if data.description is not None:
            agent.description = data.description
        if data.type is not None:
            agent.type = data.type
        if "model_id" in data.model_fields_set:
            agent.model_id = data.model_id
        if data.config is not None:
            agent.config = data.config.model_dump()

        agent = await self.repo.update(agent)
        return await self._to_read(agent)

    async def delete_agent(self, agent_id: int, force: bool = False) -> None:
        agent = await self.repo.get_by_id(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")
        from sqlalchemy import select

        from src.modules.alert.model import AlertRule

        rules = (
            await self.repo.db.scalars(
                select(AlertRule).where(AlertRule.scope_agent_id == agent_id)
            )
        ).all()
        if rules and not force:
            raise BizException(
                code=409,
                message="该Agent有关联告警规则："
                + "、".join(rule.name for rule in rules[:5])
                + "；确认后可强制一并删除",
            )
        for rule in rules:
            await self.repo.db.delete(rule)
        await self.repo.delete(agent)

    # ===== 生命周期管理 =====

    async def start_agent(self, agent_id: int) -> AgentRead:
        agent = await self.repo.get_by_id(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")
        if agent.status == "active":
            raise BizException(code=45002, message="Agent 已在运行中")

        if not await self.version_repo.get_versions_by_agent(agent_id):
            raise BizException(code=45006, message="Agent 尚未发布版本")
        agent.status = "active"
        agent = await self.repo.update(agent)
        return await self._to_read(agent)

    async def stop_agent(self, agent_id: int) -> AgentRead:
        agent = await self.repo.get_by_id(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")
        if agent.status == "inactive":
            raise BizException(code=45003, message="Agent 已停止")

        agent.status = "inactive"
        agent = await self.repo.update(agent)
        return await self._to_read(agent)

    # ===== 版本管理 =====

    async def publish(
        self, agent_id: int, data: PublishRequest, current_user: str = None
    ) -> AgentRead:
        agent = await self._locked_agent(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")

        await self._validate_references(
            AgentConfigSchema.model_validate(agent.config or {}), agent.model_id
        )
        versions = await self._capture_legacy_models(agent)
        new_version = next_version(
            [agent.version, *(item.version for item in versions)]
        )

        await self.version_repo.clear_current(agent_id)

        version = AgentVersion(
            agent_id=agent_id,
            version=new_version,
            config=snapshot_config(agent.config, agent.model_id),
            changelog=data.changelog,
            is_current=True,
            published_by=current_user,
            published_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        await self.version_repo.create(version)

        agent.version = new_version
        if agent.status == "draft":
            agent.status = "inactive"
        await self.repo.update(agent)

        return await self._to_read(agent)

    async def get_versions(self, agent_id: int) -> list[AgentVersionRead]:
        versions = await self.version_repo.get_versions_by_agent(agent_id)
        agent = await self.repo.get_by_id(agent_id)
        result = []
        for version in versions:
            config, model_id, source = read_snapshot(
                version.config, agent.model_id if agent else None
            )
            result.append(
                AgentVersionRead.model_validate(version).model_copy(
                    update={
                        "config": config,
                        "model_id": model_id,
                        "model_selection_source": source,
                    }
                )
            )
        return result

    async def rollback(self, agent_id: int, data: RollbackRequest) -> AgentRead:
        agent = await self._locked_agent(agent_id)
        if not agent:
            raise BizException(code=45001, message="Agent 不存在")

        versions = await self.version_repo.get_versions_by_agent(
            agent_id, for_update=True
        )
        if (
            data.version is not None
            and sum(item.version == data.version for item in versions) > 1
        ):
            raise BizException(code=45004, message="历史版本号重复，请按版本 ID 回滚")
        if data.version_id is not None:
            target = await self.version_repo.get_by_id(data.version_id)
        else:
            target = next(
                (
                    version
                    for version in await self.version_repo.get_versions_by_agent(
                        agent_id
                    )
                    if version.version == data.version
                ),
                None,
            )
        if not target or target.agent_id != agent_id:
            raise BizException(code=45004, message="版本不存在")

        config, model_id, source = read_snapshot(target.config, agent.model_id)
        await self._validate_references(
            AgentConfigSchema.model_validate(config), model_id
        )
        await self._capture_legacy_models(agent)
        agent.config = config
        agent.model_id = model_id
        agent.version = target.version

        await self.version_repo.clear_current(agent_id)
        target.is_current = True
        await self.version_repo.update(target)
        await self.repo.update(agent)

        return await self._to_read(agent)

    @staticmethod
    def _next_version(current: str) -> str:
        try:
            prefix = current[0]
            parts = current[1:].split(".")
            major, minor = int(parts[0]), int(parts[1])
            return f"{prefix}{major}.{minor + 1}"
        except (IndexError, ValueError):
            return "v1.0"
