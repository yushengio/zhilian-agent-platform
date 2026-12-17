import base64
import hashlib
from urllib.parse import quote, unquote

from .base import Builtin, parameters


class EncodeDecode(Builtin):
    name = "encode_decode"
    description = (
        "UTF-8 文本 Base64、URL 编解码或 MD5/SHA256 摘要；摘要不用于密码存储。"
    )
    parameters = parameters(
        {
            "operation": {
                "enum": [
                    "base64_encode",
                    "base64_decode",
                    "url_encode",
                    "url_decode",
                    "md5",
                    "sha256",
                ]
            },
            "text": {"type": "string", "maxLength": 20000},
        },
        ["operation", "text"],
    )

    async def run(self, args, ctx):
        text = args["text"]
        operations = {
            "base64_encode": lambda: base64.b64encode(text.encode()).decode(),
            "base64_decode": lambda: base64.b64decode(text, validate=True).decode(),
            "url_encode": lambda: quote(text, safe=""),
            "url_decode": lambda: unquote(text, errors="strict"),
            "md5": lambda: hashlib.md5(
                text.encode(), usedforsecurity=False
            ).hexdigest(),
            "sha256": lambda: hashlib.sha256(text.encode()).hexdigest(),
        }
        return operations[args["operation"]]()
