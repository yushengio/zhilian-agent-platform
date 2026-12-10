"""E1/E2独立手写基线：FastAPI + SDK工具循环 + SSE + 持久化。"""

import asyncio
import json
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from jsonschema import Draft202012Validator
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from .storage import Store

DEFINITION = {
    "name": "weather",
    "description": "查询演示天气",
    "parameters": {
        "type": "object",
        "properties": {"city": {"type": "string", "maxLength": 100}},
        "required": ["city"],
        "additionalProperties": False,
    },
}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None


class KnowledgeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


def event(name, data):
    return "event: " + name + "\ndata: " + json.dumps(data, ensure_ascii=False) + "\n\n"


def create_app(
    database,
    model_url="http://127.0.0.1:8091/v1",
    tool_url="http://127.0.0.1:8091/weather",
    transport=None,
    llm_client=None,
):
    application = FastAPI(title="手写搭建效率基线")
    store = Store(database)

    @application.post("/knowledge")
    async def knowledge(data: KnowledgeRequest):
        from .rag import ingest

        return {"segments": await ingest(store, data.text)}

    @application.get("/conversations/{cid}")
    async def history(cid: int):
        try:
            return await store.history(cid)
        except ValueError:
            raise HTTPException(404, "会话不存在") from None

    @application.post("/agents/{scene}/chat")
    async def chat(scene: str, data: ChatRequest):
        if scene not in {"E1", "E2"}:
            raise HTTPException(404, "场景不存在")
        try:
            cid = await store.conversation(scene, data.conversation_id)
        except ValueError:
            raise HTTPException(404, "会话不存在") from None
        previous = (await store.history(cid))["messages"]
        await store.message(cid, "user", data.message)
        chunks = []
        if scene == "E2":
            from .rag import retrieve

            chunks = await retrieve(store, data.message, cid)
        messages = [
            {"role": "system", "content": "根据工具和资料回答。\n" + "\n".join(chunks)},
            *previous,
            {"role": "user", "content": data.message},
        ]

        async def events():
            yield event("conversation", {"conversation_id": cid})
            client = llm_client or AsyncOpenAI(
                api_key="synthetic-local", base_url=model_url, max_retries=0, timeout=15
            )
            try:
                async with asyncio.timeout(30):
                    for _ in range(6):
                        stream = await client.chat.completions.create(
                            model="cg_loadtest_model",
                            messages=messages,
                            tools=[{"type": "function", "function": DEFINITION}],
                            stream=True,
                            stream_options={"include_usage": True},
                            extra_body={"mock_tool_call": True},
                        )
                        content = ""
                        calls = {}
                        try:
                            async for chunk in stream:
                                if not chunk.choices:
                                    continue
                                delta = chunk.choices[0].delta
                                if delta.content:
                                    content += delta.content
                                    yield event("token", {"delta": delta.content})
                                for part in delta.tool_calls or []:
                                    call = calls.setdefault(
                                        part.index,
                                        {
                                            "id": part.id or "",
                                            "type": "function",
                                            "function": {"name": "", "arguments": ""},
                                        },
                                    )
                                    if part.id:
                                        call["id"] = part.id
                                    if part.function:
                                        if part.function.name:
                                            call["function"]["name"] += (
                                                part.function.name
                                            )
                                        if part.function.arguments:
                                            call["function"]["arguments"] += (
                                                part.function.arguments
                                            )
                        finally:
                            await stream.close()
                        assistant = {"role": "assistant", "content": content}
                        if calls:
                            assistant["tool_calls"] = list(calls.values())
                        messages.append(assistant)
                        await store.message(
                            cid, "assistant", content, assistant.get("tool_calls")
                        )
                        if not calls:
                            yield event("done", {"conversation_id": cid})
                            return
                        for call in calls.values():
                            arguments = {}
                            success = False
                            try:
                                if call["function"]["name"] != "weather":
                                    raise ValueError("工具不允许")
                                arguments = json.loads(call["function"]["arguments"])
                                Draft202012Validator(DEFINITION["parameters"]).validate(
                                    arguments
                                )
                                async with httpx.AsyncClient(
                                    transport=transport,
                                    timeout=3,
                                    follow_redirects=False,
                                    trust_env=False,
                                ) as http:
                                    response = await http.get(
                                        tool_url, params=arguments
                                    )
                                    response.raise_for_status()
                                    output = response.json()
                                success = True
                            except Exception as exc:
                                output = {"error": type(exc).__name__}
                            serialized = json.dumps(output, ensure_ascii=False)
                            if len(serialized) > 4000:
                                output = {"truncated": serialized[:4000]}
                            await store.tool_log(
                                cid, "weather", arguments, output, success
                            )
                            payload = json.dumps(output, ensure_ascii=False)
                            await store.message(
                                cid, "tool", payload, tool_call_id=call["id"]
                            )
                            messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": call["id"],
                                    "content": payload,
                                }
                            )
                    yield event("error", {"message": "工具轮数上限"})
            except Exception as exc:
                yield event("error", {"message": type(exc).__name__})
            finally:
                if llm_client is None:
                    await client.close()

        return StreamingResponse(events(), media_type="text/event-stream")

    return application


app = create_app(Path(os.getenv("CG_BASELINE_DB", ".cache/loadtest/manual.sqlite")))
