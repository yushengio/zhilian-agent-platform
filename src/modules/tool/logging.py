"""执行器统一记录成功、校验失败和超时；运行时另保存工具消息。"""

import json

from src.infra.database import AsyncSessionLocal
from src.modules.tool.model import ToolCallLog


async def write_tool_log(tool, arguments, result, ctx):
    output = (
        result.output
        if isinstance(result.output, str)
        else json.dumps(result.output, ensure_ascii=False, default=str)
    )
    record = ToolCallLog(
        tool_id=tool.id or 0,
        tool_name=tool.name,
        source=ctx["source"],
        agent_id=ctx.get("agent_id"),
        conversation_id=ctx.get("conversation_id"),
        message_id=ctx.get("message_id"),
        arguments=arguments,
        output=(output or "")[:4000],
        success=result.success,
        error_message=result.error,
        latency_ms=result.latency_ms,
    )
    db = ctx.get("db")
    if db is not None:
        db.add(record)
        await db.flush()
    else:
        async with AsyncSessionLocal() as session:
            session.add(record)
            await session.commit()
