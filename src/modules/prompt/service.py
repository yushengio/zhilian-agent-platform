from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult
from src.core.deps import PageParams
from src.core.exceptions import BizException
from src.core.version_utils import next_version
from src.modules.prompt.model import Prompt, PromptVersion
from src.modules.prompt.repository import PromptRepository, PromptVersionRepository
from src.modules.prompt.schema import (
    PromptCreate,
    PromptRead,
    PromptUpdate,
    PromptVersionRead,
    PublishRequest,
    RollbackRequest,
)


class PromptService:
    def __init__(self, db: AsyncSession):
        self.repo = PromptRepository(db)
        self.version_repo = PromptVersionRepository(db)

    async def _locked_prompt(self, prompt_id: int):
        prompt = await self.repo.db.scalar(select(Prompt).where(Prompt.id == prompt_id).with_for_update().execution_options(populate_existing=True))
        if prompt is None:
            raise BizException(code=42001, message="Prompt 不存在")
        return prompt

    def _to_read(self, prompt: Prompt) -> PromptRead:
        return PromptRead(
            id=prompt.id,
            name=prompt.name,
            description=prompt.description,
            category=prompt.category,
            tags=prompt.tags or [],
            content=prompt.content,
            variables=prompt.variables or [],
            version=prompt.version,
            status=prompt.status,
            created_by=prompt.created_by,
        )

    async def create_prompt(
        self, data: PromptCreate, current_user: str = None
    ) -> PromptRead:
        prompt = Prompt(
            name=data.name,
            description=data.description,
            category=data.category,
            tags=data.tags,
            content=data.content,
            variables=[v.model_dump() for v in data.variables],
            version="v0.1",
            status="draft",
            created_by=current_user,
        )
        prompt = await self.repo.create(prompt)
        return self._to_read(prompt)

    async def get_prompt(self, prompt_id: int) -> PromptRead:
        prompt = await self.repo.get_by_id(prompt_id)
        if not prompt:
            raise BizException(code=42001, message="Prompt 不存在")
        return self._to_read(prompt)

    async def list_prompts(self, params: PageParams) -> PageResult[PromptRead]:
        """分页查询 Prompt 列表"""
        items, total = await self.repo.search_page(
            offset=params.offset,
            limit=params.page_size,
            keyword=params.keyword,
        )
        return PageResult(
            items=[self._to_read(p) for p in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def update_prompt(self, prompt_id: int, data: PromptUpdate) -> PromptRead:
        prompt = await self.repo.get_by_id(prompt_id)
        if not prompt:
            raise BizException(code=42001, message="Prompt 不存在")

        if data.name is not None:
            prompt.name = data.name
        if data.description is not None:
            prompt.description = data.description
        if data.category is not None:
            prompt.category = data.category
        if data.tags is not None:
            prompt.tags = data.tags
        if data.content is not None:
            prompt.content = data.content
        if data.variables is not None:
            prompt.variables = [v.model_dump() for v in data.variables]

        prompt = await self.repo.update(prompt)
        return self._to_read(prompt)

    async def delete_prompt(self, prompt_id: int) -> None:
        from src.modules.agent.references import reject_referenced_resource

        await reject_referenced_resource(self.repo.db, "prompt", prompt_id)
        prompt = await self.repo.get_by_id(prompt_id)
        if not prompt:
            raise BizException(code=42001, message="Prompt 不存在")
        await self.repo.delete_by_id(prompt_id)

    async def publish(
        self, prompt_id: int, data: PublishRequest, current_user: str = None
    ) -> PromptRead:
        """发布新版本"""
        prompt = await self._locked_prompt(prompt_id)
        if not prompt:
            raise BizException(code=42001, message="Prompt 不存在")

        # 1. 计算新版本号
        versions = await self.version_repo.get_versions_by_prompt(prompt_id, for_update=True)
        new_version = next_version([prompt.version, *(item.version for item in versions)])

        # 2. 将旧版本的 is_current 设为 False
        await self.version_repo.clear_current(prompt_id)

        # 3. 创建版本快照
        version = PromptVersion(
            prompt_id=prompt_id,
            version=new_version,
            content=prompt.content,
            changelog=data.changelog,
            is_current=True,
            published_by=current_user,
            published_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        await self.version_repo.create(version)

        # 4. 更新 Prompt 主表
        prompt.version = new_version
        prompt.status = "published"
        await self.repo.update(prompt)

        return self._to_read(prompt)

    async def get_versions(self, prompt_id: int) -> list[PromptVersionRead]:
        """获取版本列表"""
        versions = await self.version_repo.get_versions_by_prompt(prompt_id)
        return [PromptVersionRead.model_validate(v) for v in versions]

    async def rollback(self, prompt_id: int, data: RollbackRequest) -> PromptRead:
        """回滚到指定版本"""
        prompt = await self._locked_prompt(prompt_id)
        if not prompt:
            raise BizException(code=42001, message="Prompt 不存在")

        # 1. 查找目标版本
        versions = await self.version_repo.get_versions_by_prompt(prompt_id, for_update=True)
        if data.version is not None and sum(item.version == data.version for item in versions) > 1:
            raise BizException(code=42002, message="历史版本号重复，请按版本 ID 回滚")
        if data.version_id is not None:
            target_version = await self.version_repo.get_by_id(data.version_id)
        else:
            target_version = next(
                (
                    version
                    for version in await self.version_repo.get_versions_by_prompt(
                        prompt_id
                    )
                    if version.version == data.version
                ),
                None,
            )
        if not target_version or target_version.prompt_id != prompt_id:
            raise BizException(code=42002, message="版本不存在")

        # 2. 用目标版本的内容覆盖当前内容
        prompt.content = target_version.content
        prompt.version = target_version.version

        # 3. 更新 is_current 标记
        await self.version_repo.clear_current(prompt_id)
        target_version.is_current = True
        await self.version_repo.update(target_version)

        await self.repo.update(prompt)
        return self._to_read(prompt)

    @staticmethod
    def _next_version(current: str) -> str:
        """版本号递增：v1.2 → v1.3"""
        try:
            prefix = current[0]  # "v"
            parts = current[1:].split(".")
            major, minor = int(parts[0]), int(parts[1])
            return f"{prefix}{major}.{minor + 1}"
        except (IndexError, ValueError):
            return "v1.0"
