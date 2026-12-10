"""只在本地测试进程运行的 OpenAI 兼容模拟模型。"""

import asyncio
import hashlib
import json
import os
import random
import time
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse


@dataclass
class MockConfig:
    first_token_ms: float = float(os.getenv("CG_MOCK_FIRST_TOKEN_MS", "800"))
    tokens_per_second: float = float(os.getenv("CG_MOCK_TOKENS_PER_SECOND", "30"))
    output_tokens: int = int(os.getenv("CG_MOCK_OUTPUT_TOKENS", "200"))
    error_rate: float = float(os.getenv("CG_MOCK_ERROR_RATE", "0"))


config = MockConfig()
app = FastAPI(title="本地压测模拟模型")


@app.get("/health")
async def health():
    return {"status": "ok", "config": vars(config)}


@app.get("/v1/models")
async def models():
    return {"object": "list", "data": [{"id": "cg-loadtest-model", "object": "model"}]}


@app.get("/weather")
async def weather(city: str = "demo"):
    return {"city": city, "temperature": 20, "condition": "sunny"}


@app.post("/v1/chat/completions")
async def completions(body: dict):
    if random.random() < config.error_rate:
        raise HTTPException(503, "synthetic_error")
    messages = body.get("messages", [])
    # 在最后一条用户消息之后出现tool回复，视为已完成工具轮。
    last_user = max(
        (i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1
    )
    tool_done = any(m.get("role") == "tool" for m in messages[last_user + 1 :])
    requested = (
        body.get("tools")
        and not tool_done
        and (
            any(
                "loadtest:S2" in str(m.get("content", ""))
                for m in messages[last_user : last_user + 1]
            )
            or body.get("mock_tool_call", False)
        )
    )
    name = body["tools"][0]["function"]["name"] if requested else None
    args = {"expression": "1+2"} if name == "calculator" else {"city": "demo"}
    tool_call = {
        "id": "mock-tool",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }
    size = max(1, min(2000, config.output_tokens))
    usage = {
        "prompt_tokens": 10,
        "completion_tokens": 4 if requested else size,
        "total_tokens": 14 if requested else 10 + size,
    }
    base = {
        "id": "mock-completion",
        "created": int(time.time()),
        "model": body.get("model", "cg-loadtest-model"),
    }
    if not body.get("stream", False):
        await asyncio.sleep(config.first_token_ms / 1000)
        if not requested:
            await asyncio.sleep((size - 1) / max(0.1, config.tokens_per_second))
        message = (
            {"role": "assistant", "content": None, "tool_calls": [tool_call]}
            if requested
            else {"role": "assistant", "content": "好" * size}
        )
        return {
            **base,
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if requested else "stop",
                }
            ],
            "usage": usage,
        }

    async def events():
        await asyncio.sleep(config.first_token_ms / 1000)

        def frame(delta, finish=None, usage_data=None):
            data = {
                **base,
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
            if usage_data is not None:
                data["usage"] = usage_data
            return "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"

        if requested:
            yield frame(
                {"tool_calls": [{"index": 0, **tool_call}]}, "tool_calls", usage
            )
        else:
            for index in range(size):
                if index:
                    await asyncio.sleep(1 / max(0.1, config.tokens_per_second))
                yield frame({"content": "好"})
            yield frame({}, "stop", usage)
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/v1/embeddings")
async def embeddings(body: dict):
    inputs = body.get("input", [])
    if isinstance(inputs, str):
        inputs = [inputs]
    dim = max(1, min(4096, int(body.get("dimensions", 1024))))
    data = []
    for index, value in enumerate(inputs):
        digest = hashlib.sha256(str(value).encode()).digest()
        vector = [(digest[i % len(digest)] / 255 - 0.5) for i in range(dim)]
        data.append({"object": "embedding", "index": index, "embedding": vector})
    return {
        "object": "list",
        "model": body.get("model", "mock"),
        "data": data,
        "usage": {"prompt_tokens": len(inputs), "total_tokens": len(inputs)},
    }
