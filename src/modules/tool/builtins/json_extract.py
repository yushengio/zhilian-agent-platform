import json
import re

from .base import Builtin, parameters


class JsonExtract(Builtin):
    name = "json_extract"
    description = "从 JSON 文本按简单路径 a.b[0].c 提取值；不支持表达式。"
    parameters = parameters(
        {
            "json_text": {"type": "string", "maxLength": 20000},
            "path": {"type": "string", "maxLength": 256},
        },
        ["json_text", "path"],
    )

    async def run(self, args, ctx):
        path = args["path"]
        if not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*|\[\d{1,6}\])*", path
        ):
            raise ValueError("路径仅支持 a.b[0].c")
        value = json.loads(args["json_text"])
        for key, index in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\]", path):
            value = value[key] if key else value[int(index)]
        return value
