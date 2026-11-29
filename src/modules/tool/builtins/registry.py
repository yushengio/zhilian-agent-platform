import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from src.modules.tool.builtins.calculator import calculate

BUILTINS = {
    "get_current_time": {
        "description": "返回指定时区的当前日期时间和星期。",
        "parameters": {
            "type": "object",
            "properties": {"timezone": {"type": "string", "default": "Asia/Shanghai"}},
            "additionalProperties": False,
        },
    },
    "calculator": {
        "description": "计算安全的算术表达式。",
        "parameters": {
            "type": "object",
            "properties": {"expression": {"type": "string"}},
            "required": ["expression"],
            "additionalProperties": False,
        },
    },
    "knowledge_search": {
        "description": "在当前 Agent 绑定的知识库中检索资料。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


async def sync_builtins(session) -> int:
    from sqlalchemy import select

    from src.modules.tool.model import Tool

    created = 0
    for name, definition in BUILTINS.items():
        tool = await session.scalar(select(Tool).where(Tool.name == name))
        if tool is None:
            tool = Tool(name=name, type="builtin", status="enabled")
            session.add(tool)
            created += 1
        tool.type = "builtin"
        tool.status = "enabled"
        tool.description = definition["description"]
        tool.config = None
        tool.function_definition = {"name": name, **definition}
    return created


async def run_builtin(name: str, args: dict, ctx: dict):
    if name == "calculator":
        try:
            return await asyncio.wait_for(asyncio.to_thread(calculate, args["expression"]), timeout=1)
        except asyncio.TimeoutError as exc:
            raise ValueError("计算超时，请简化表达式") from exc
    if name == "get_current_time":
        zone_name = args.get("timezone", "Asia/Shanghai")
        now = datetime.now(ZoneInfo(zone_name))
        return {
            "timezone": zone_name,
            "datetime": now.isoformat(),
            "weekday": now.strftime("%A"),
        }
    if name == "knowledge_search":
        kb_ids = ctx.get("knowledge_base_ids") or args.get("knowledge_base_ids") or []
        if not kb_ids:
            return "当前 Agent 没有绑定知识库。"
        db = ctx.get("db")
        if db is None:
            raise ValueError("检索知识库需要数据库上下文")
        from src.modules.knowledge.retrieval import retrieve
        from src.modules.usage.service import UsageContext

        chunks = await retrieve(
            db,
            kb_ids,
            args["query"],
            strategy=ctx.get("retrieval_strategy", "hybrid"),
            top_k=min(10, max(1, int(args.get("top_k", 5)))),
            similarity_threshold=ctx.get("similarity_threshold", 0.5),
            usage_ctx=UsageContext(
                source="embedding_query",
                user_id=ctx.get("user_id"),
                agent_id=ctx.get("agent_id"),
                conversation_id=ctx.get("conversation_id"),
                message_id=ctx.get("message_id"),
            ),
            count_hits=True,
        )
        if not chunks:
            return "没有找到相关资料。"
        return "\n".join(
            f"[{index}] {chunk.document_name} 第 {chunk.position + 1} 段：{chunk.content}"
            for index, chunk in enumerate(chunks, 1)
        )
    raise ValueError("未知的内置工具")
