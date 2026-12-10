from .calculator import Calculator
from .current_time import CurrentTime
from .date_calc import DateCalc
from .encode_decode import EncodeDecode
from .json_extract import JsonExtract
from .knowledge_search import KnowledgeSearch
from .regex_extract import RegexExtract
from .text_stats import TextStats
from .unit_convert import UnitConvert
from .web_fetch import WebFetch

REGISTRY = {
    tool.name: tool
    for tool in [
        cls()
        for cls in (
            Calculator,
            CurrentTime,
            KnowledgeSearch,
            JsonExtract,
            DateCalc,
            UnitConvert,
            RegexExtract,
            TextStats,
            EncodeDecode,
            WebFetch,
        )
    ]
}
BUILTINS = {name: tool.definition for name, tool in REGISTRY.items()}


async def sync_builtins(session) -> int:
    from sqlalchemy import select

    from src.modules.tool.model import Tool

    created = 0
    for name, definition in BUILTINS.items():
        tool = await session.scalar(select(Tool).where(Tool.name == name))
        if tool is None:
            tool = Tool(name=name, type="builtin", status="enabled")
            session.add(tool)
            created += 1
        tool.type = "builtin"
        tool.description = definition["description"]
        tool.config = {"max_response_chars": 4000}
        tool.function_definition = {"name": name, **definition}
    return created


async def run_builtin(name, args, ctx):
    if name not in REGISTRY:
        raise ValueError("未知的内置工具")
    return await REGISTRY[name].run(args, ctx)
