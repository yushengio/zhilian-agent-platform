import re

from .base import Builtin, parameters


class TextStats(Builtin):
    name = "text_stats"
    description = "统计字符、非空白字符、单词及汉字、行和非空段落数量。"
    parameters = parameters({"text": {"type": "string", "maxLength": 20000}}, ["text"])

    async def run(self, args, ctx):
        text = args["text"]
        return {
            "characters": len(text),
            "non_whitespace": len(re.sub(r"\s", "", text)),
            "words": len(re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]", text)),
            "lines": len(text.splitlines()),
            "paragraphs": len([p for p in re.split(r"\n\s*\n", text) if p.strip()]),
        }
