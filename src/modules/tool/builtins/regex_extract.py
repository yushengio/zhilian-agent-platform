import asyncio

import regex

from .base import Builtin, parameters


class RegexExtract(Builtin):
    name = "regex_extract"
    description = (
        "正则提取最多100条完整匹配；模式最多200字符、文本最多20000字符，匹配50ms超时。"
    )
    parameters = parameters(
        {
            "pattern": {"type": "string", "maxLength": 200},
            "text": {"type": "string", "maxLength": 20000},
        },
        ["pattern", "text"],
    )

    def _match(self, args):
        result = []
        for match in regex.finditer(
            args["pattern"], args["text"], timeout=0.05, concurrent=True
        ):
            result.append(match.group(0))
            if len(result) >= 100:
                break
        return result

    async def run(self, args, ctx):
        return await asyncio.to_thread(self._match, args)
