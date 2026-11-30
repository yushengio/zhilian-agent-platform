import json
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult
from src.core.deps import PageParams
from src.core.exceptions import BizException
from src.modules.tool.executor import (
    execute_tool,
    validate_function_definition,
    validate_http_config,
)
from src.modules.tool.model import Tool, ToolCallLog
from src.modules.tool.repository import ToolRepository
from src.modules.tool.schema import (
    ToolCreate,
    ToolRead,
    ToolTestRequest,
    ToolTestResponse,
    ToolUpdate,
)
from src.utils.crypto_utils import encrypt


class ToolService:
    def __init__(self, db: AsyncSession):
        self.repo = ToolRepository(db)
        self.db = db

    @staticmethod
    def _config_for_response(config: dict | None) -> dict | None:
        if config is None:
            return None
        result = dict(config)
        if "headers" in result:
            result["headers"] = {key: "******" for key in (result.get("headers") or {})}
        return result

    async def _stats(self, tool_ids: list[int]) -> dict[int, dict]:
        if not tool_ids:
            return {}
        since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=7)
        result = await self.db.execute(
            select(
                ToolCallLog.tool_id,
                func.count(ToolCallLog.id),
                func.coalesce(
                    func.sum(case((ToolCallLog.success.is_(True), 1), else_=0)), 0
                ),
                func.avg(ToolCallLog.latency_ms),
            )
            .where(ToolCallLog.tool_id.in_(tool_ids), ToolCallLog.created_at >= since)
            .group_by(ToolCallLog.tool_id)
        )
        stats = {}
        for tool_id, calls, successes, avg_latency in result.all():
            stats[tool_id] = {
                "call_count_7d": int(calls),
                "success_rate": round(float(successes) * 100 / calls, 2)
                if calls
                else 0,
                "avg_latency": round(float(avg_latency or 0)),
            }
        return stats

    async def _to_read_many(self, tools: list[Tool]) -> list[ToolRead]:
        stats = await self._stats([tool.id for tool in tools])
        return [self._to_read(tool, stats.get(tool.id)) for tool in tools]

    def _to_read(self, tool: Tool, stats: dict | None = None) -> ToolRead:
        return ToolRead(
            id=tool.id,
            name=tool.name,
            description=tool.description,
            type=tool.type,
            status=tool.status,
            config=self._config_for_response(tool.config),
            function_definition=tool.function_definition,
            call_count_7d=(stats or {}).get("call_count_7d", 0),
            success_rate=(stats or {}).get("success_rate", 0),
            avg_latency=(stats or {}).get("avg_latency", 0),
            created_by=tool.created_by,
        )

    async def _validate_definition(
        self, definition: dict | None, exclude_tool_id: int | None = None
    ) -> None:
        if not definition:
            raise BizException(code=44003, message="必须提供 function_definition")
        try:
            validate_function_definition(definition)
        except Exception as exc:
            raise BizException(code=44003, message=str(exc)) from None
        duplicate_stmt = select(Tool.id).where(
            func.json_unquote(func.json_extract(Tool.function_definition, "$.name"))
            == definition["name"],
        )
        if exclude_tool_id is not None:
            duplicate_stmt = duplicate_stmt.where(Tool.id != exclude_tool_id)
        duplicate = await self.db.scalar(duplicate_stmt.limit(1))
        if duplicate is not None:
            raise BizException(
                code=44004, message=f"函数名 '{definition['name']}' 已存在"
            )

    @staticmethod
    def _origin(url: str | None) -> tuple[str, str, int] | None:
        """同源路径修改可保留密钥，来源无法判定时按变更处理。"""
        try:
            parts = httpx.URL(url or "")
            if parts.scheme not in {"http", "https"} or not parts.raw_host:
                return None
            host = parts.raw_host.decode("ascii").rstrip(".").lower()
            return (
                parts.scheme.lower(),
                host,
                parts.port or (443 if parts.scheme == "https" else 80),
            )
        except (ValueError, UnicodeError, httpx.InvalidURL):
            return None

    @staticmethod
    def _encrypt_headers(
        config: dict | None, previous: dict | None = None
    ) -> dict | None:
        if config is None:
            return None
        result = dict(config)
        headers = dict(result.get("headers") or {})
        old_headers = (previous or {}).get("headers") or {}
        origin = ToolService._origin(result.get("url"))
        same_origin = origin is not None and origin == ToolService._origin(
            (previous or {}).get("url")
        )
        for key, value in list(headers.items()):
            if value == "******":
                if key not in old_headers:
                    raise ValueError("密钥占位符没有可保留的旧值，请重新填写")
                if same_origin:
                    headers[key] = old_headers[key]
                else:
                    # 新目标只能接收显式提供的新值，不能继承不可读的旧凭据。
                    headers.pop(key)
            elif value:
                headers[key] = encrypt(value)
        result["headers"] = headers
        return result

    async def create_tool(self, data: ToolCreate, current_user: str = None) -> ToolRead:
        if data.type == "builtin":
            raise BizException(
                code=44005, message="内置工具由平台维护，不能通过接口创建"
            )
        existing = await self.repo.get_by_name(data.name)
        if existing:
            raise BizException(code=44001, message=f"工具 '{data.name}' 已存在")
        definition = (
            data.function_definition.model_dump() if data.function_definition else None
        )
        await self._validate_definition(definition)
        try:
            config = validate_http_config(data.config)
            encrypted_config = self._encrypt_headers(config)
        except Exception as exc:
            raise BizException(code=44006, message=str(exc)) from None
        tool = Tool(
            name=data.name,
            description=data.description,
            type="http_api",
            config=encrypted_config,
            function_definition=definition,
            status="disabled",
            created_by=current_user,
        )
        tool = await self.repo.create(tool)
        return self._to_read(tool)

    async def get_tool(self, tool_id: int) -> ToolRead:
        tool = await self.repo.get_by_id(tool_id)
        if not tool:
            raise BizException(code=44002, message="工具不存在")
        return (await self._to_read_many([tool]))[0]

    async def list_tools(self, params: PageParams) -> PageResult[ToolRead]:
        items, total = await self.repo.search_page(
            offset=params.offset, limit=params.page_size, keyword=params.keyword
        )
        return PageResult(
            items=await self._to_read_many(items),
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def update_tool(self, tool_id: int, data: ToolUpdate) -> ToolRead:
        tool = await self.repo.get_by_id(tool_id)
        if not tool:
            raise BizException(code=44002, message="工具不存在")
        if data.name is not None:
            if tool.type == "builtin" and data.name != tool.name:
                raise BizException(code=44007, message="内置工具名称不可修改")
            existing = await self.repo.get_by_name(data.name)
            if existing and existing.id != tool.id:
                raise BizException(code=44001, message=f"工具 '{data.name}' 已存在")
            tool.name = data.name
        if data.description is not None:
            tool.description = data.description
        if tool.type == "builtin":
            if data.config is not None or data.function_definition is not None:
                raise BizException(code=44007, message="内置工具配置不可修改")
            if data.status is not None:
                tool.status = data.status
        else:
            if data.config is not None:
                try:
                    validated = validate_http_config(data.config)
                    tool.config = self._encrypt_headers(validated, tool.config)
                except Exception as exc:
                    raise BizException(code=44006, message=str(exc)) from None
            if data.function_definition is not None:
                definition = data.function_definition.model_dump()
                await self._validate_definition(definition, exclude_tool_id=tool.id)
                tool.function_definition = definition
            if data.status is not None:
                tool.status = data.status
        tool = await self.repo.update(tool)
        return (await self._to_read_many([tool]))[0]

    async def delete_tool(self, tool_id: int) -> None:
        from src.modules.agent.references import reject_referenced_resource

        await reject_referenced_resource(self.repo.db, "tool", tool_id)
        tool = await self.repo.get_by_id(tool_id)
        if not tool:
            raise BizException(code=44002, message="工具不存在")
        if tool.type == "builtin":
            raise BizException(code=44008, message="内置工具不能删除")
        await self.repo.delete_by_id(tool_id)

    async def enable_tool(self, tool_id: int) -> ToolRead:
        return await self._set_status(tool_id, "enabled")

    async def disable_tool(self, tool_id: int) -> ToolRead:
        return await self._set_status(tool_id, "disabled")

    async def _set_status(self, tool_id: int, status: str) -> ToolRead:
        tool = await self.repo.get_by_id(tool_id)
        if not tool:
            raise BizException(code=44002, message="工具不存在")
        tool.status = status
        await self.repo.update(tool)
        return (await self._to_read_many([tool]))[0]

    async def test_tool(self, tool_id: int, data: ToolTestRequest) -> ToolTestResponse:
        tool = await self.repo.get_by_id(tool_id)
        if not tool:
            raise BizException(code=44002, message="工具不存在")
        context = {
            "db": self.db,
            "knowledge_base_ids": data.input.get("knowledge_base_ids", []),
        }
        tool_input = dict(data.input)
        if tool.name == "knowledge_search":
            tool_input.pop("knowledge_base_ids", None)
        result = await execute_tool(tool, tool_input, context)
        await self._write_log(tool, "tool_test", data.input, result)
        return ToolTestResponse(
            success=result.success,
            output=result.output,
            error=result.error,
            latency_ms=result.latency_ms,
        )

    async def _write_log(
        self, tool: Tool, source: str, arguments: dict, result, **context
    ) -> None:
        from src.modules.tool.model import ToolCallLog

        output = (
            result.output
            if isinstance(result.output, str)
            else json.dumps(result.output, ensure_ascii=False, default=str)
        )
        self.db.add(
            ToolCallLog(
                tool_id=tool.id,
                tool_name=tool.name,
                source=source,
                agent_id=context.get("agent_id"),
                conversation_id=context.get("conversation_id"),
                message_id=context.get("message_id"),
                arguments=arguments,
                output=(output or "")[:4000],
                success=result.success,
                error_message=result.error,
                latency_ms=result.latency_ms,
            )
        )
