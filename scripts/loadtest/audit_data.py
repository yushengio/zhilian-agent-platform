"""压测结束后核对成功请求的消息持久化，输出计数而非正文。"""

import argparse
import asyncio
import json
from pathlib import Path

from scripts.loadtest.environment import assert_isolated, configure


async def audit(result_path):
    assert_isolated()
    from sqlalchemy import func, select

    import src.main  # noqa: F401
    from src.infra.database import AsyncSessionLocal, engine
    from src.modules.conversation.model import Conversation, Message
    from src.modules.tool.model import ToolCallLog
    from src.modules.usage.model import LLMUsageLog

    data = json.loads(result_path.read_text(encoding="utf-8"))
    successful = [
        r["conversation_id"]
        for s in data["stages"]
        for r in s["requests"]
        if r["success"]
    ]
    unique = set(successful)
    async with AsyncSessionLocal() as db:
        completed = (
            set(
                (
                    await db.scalars(
                        select(Conversation.id).where(
                            Conversation.id.in_(unique),
                            Conversation.status == "completed",
                        )
                    )
                ).all()
            )
            if unique
            else set()
        )
        assistant = (
            set(
                (
                    await db.scalars(
                        select(Message.conversation_id).where(
                            Message.conversation_id.in_(unique),
                            Message.role == "assistant",
                            Message.status == "success",
                        )
                    )
                ).all()
            )
            if unique
            else set()
        )
        bills = (
            await db.scalar(
                select(func.count())
                .select_from(LLMUsageLog)
                .where(LLMUsageLog.conversation_id.in_(unique))
            )
            if unique
            else 0
        )
        logs = (
            await db.scalar(
                select(func.count())
                .select_from(ToolCallLog)
                .where(ToolCallLog.conversation_id.in_(unique))
            )
            if unique
            else 0
        )
    await engine.dispose()
    result = {
        "successful_requests": len(successful),
        "unique_conversations": len(unique),
        "completed_conversations": len(completed),
        "conversations_with_successful_assistant": len(assistant),
        "usage_log_rows": bills,
        "tool_call_log_rows": logs,
        "all_successful_persisted": unique == completed == assistant,
    }
    target = result_path.with_name(result_path.stem + "-persistence.json")
    target.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    if not result["all_successful_persisted"]:
        raise RuntimeError("成功请求持久化核查失败")


if __name__ == "__main__":
    configure()
    parser = argparse.ArgumentParser()
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    asyncio.run(audit(args.result))
