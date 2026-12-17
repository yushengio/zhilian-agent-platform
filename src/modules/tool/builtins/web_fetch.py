from bs4 import BeautifulSoup

from .base import Builtin, parameters


class WebFetch(Builtin):
    name = "web_fetch"
    description = (
        "抓取公网 HTTP(S) 页面正文，拒绝重定向，响应最多1MiB，正文最多20000字符。"
    )
    parameters = parameters({"url": {"type": "string", "maxLength": 2048}}, ["url"])

    @staticmethod
    def extract_text(text):
        soup = BeautifulSoup(text, "html.parser")
        for element in soup(["script", "style", "noscript"]):
            element.decompose()
        return soup.get_text(" ", strip=True)

    async def run(self, args, ctx):
        from src.modules.tool.executor import execute_http_tool

        result = await execute_http_tool(
            {
                "url": args["url"],
                "method": "GET",
                "timeout": 5000,
                "max_response_chars": 20000,
            },
            {"parameters": {"type": "object"}},
            {},
            response_transform=self.extract_text,
        )
        if not result.success:
            raise ValueError(result.error)
        return result.output
