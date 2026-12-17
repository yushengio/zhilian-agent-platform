"""手写基线的独立 SQLite 持久化（不接触平台数据库）。"""

import asyncio
import json
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, path):
        self.path = Path(path)

    def _run(self, operation):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            db.executescript("""CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY,scene TEXT,retrieved TEXT);
            CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,conversation_id INTEGER,role TEXT,content TEXT,tool_calls TEXT,tool_call_id TEXT);
            CREATE TABLE IF NOT EXISTS tool_logs(id INTEGER PRIMARY KEY,conversation_id INTEGER,name TEXT,arguments TEXT,output TEXT,success INTEGER);
            CREATE TABLE IF NOT EXISTS knowledge(id INTEGER PRIMARY KEY,content TEXT);""")
            return operation(db)

    async def run(self, operation):
        return await asyncio.to_thread(self._run, operation)

    async def conversation(self, scene, cid=None):
        def operation(db):
            if cid is not None:
                row = db.execute(
                    "SELECT * FROM conversations WHERE id=? AND scene=?", (cid, scene)
                ).fetchone()
                if row is None:
                    raise ValueError("会话不存在")
                return cid
            return db.execute(
                "INSERT INTO conversations(scene,retrieved) VALUES(?,?)", (scene, "[]")
            ).lastrowid

        return await self.run(operation)

    async def message(self, cid, role, content="", tool_calls=None, tool_call_id=None):
        await self.run(
            lambda db: db.execute(
                "INSERT INTO messages(conversation_id,role,content,tool_calls,tool_call_id) VALUES(?,?,?,?,?)",
                (
                    cid,
                    role,
                    content,
                    json.dumps(tool_calls) if tool_calls else None,
                    tool_call_id,
                ),
            )
        )

    async def tool_log(self, cid, name, arguments, output, success):
        await self.run(
            lambda db: db.execute(
                "INSERT INTO tool_logs(conversation_id,name,arguments,output,success) VALUES(?,?,?,?,?)",
                (
                    cid,
                    name,
                    json.dumps(arguments),
                    json.dumps(output, ensure_ascii=False),
                    int(success),
                ),
            )
        )

    async def history(self, cid):
        def operation(db):
            conversation = db.execute(
                "SELECT * FROM conversations WHERE id=?", (cid,)
            ).fetchone()
            if conversation is None:
                raise ValueError("会话不存在")
            messages = []
            for row in db.execute(
                "SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (cid,)
            ):
                message = {"role": row["role"], "content": row["content"]}
                if row["tool_calls"]:
                    message["tool_calls"] = json.loads(row["tool_calls"])
                if row["tool_call_id"]:
                    message["tool_call_id"] = row["tool_call_id"]
                messages.append(message)
            logs = [
                {
                    **dict(row),
                    "arguments": json.loads(row["arguments"]),
                    "output": json.loads(row["output"]),
                    "success": bool(row["success"]),
                }
                for row in db.execute(
                    "SELECT * FROM tool_logs WHERE conversation_id=? ORDER BY id",
                    (cid,),
                )
            ]
            return {
                "messages": messages,
                "tool_logs": logs,
                "retrieved": json.loads(conversation["retrieved"]),
            }

        return await self.run(operation)
