"""任务12：统一执行与十个安全内置工具。"""

import asyncio
from types import SimpleNamespace

import pytest

from src.modules.tool.executor import execute_tool


def builtin(name, config=None):
    from src.modules.tool.builtins.registry import BUILTINS

    return SimpleNamespace(
        id=0,
        name=name,
        type="builtin",
        config=config,
        function_definition={"name": name, **BUILTINS[name]},
    )


def test_registry_declares_ten_independent_timed_tools():
    from src.modules.tool.builtins.registry import REGISTRY

    assert len(REGISTRY) >= 10
    assert len({type(v) for v in REGISTRY.values()}) == len(REGISTRY)
    assert all(
        v.name == name and v.timeout > 0 and callable(v.run)
        for name, v in REGISTRY.items()
    )


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "name,args,expected",
    [
        ("calculator", {"expression": "2+3"}, "5"),
        ("json_extract", {"json_text": '{"a":{"b":[{"c":3}]}}', "path": "a.b[0].c"}, 3),
        (
            "date_calc",
            {"operation": "add", "date": "2026-12-10", "days": 2},
            "2026-12-12",
        ),
        (
            "date_calc",
            {"operation": "diff", "date": "2026-12-10", "other_date": "2026-12-12"},
            2,
        ),
        ("date_calc", {"operation": "weekday", "date": "2026-12-10"}, 4),
        ("unit_convert", {"value": 1, "from_unit": "km", "to_unit": "m"}, 1000),
        ("unit_convert", {"value": 32, "from_unit": "F", "to_unit": "C"}, 0),
        ("unit_convert", {"value": 1, "from_unit": "MiB", "to_unit": "KiB"}, 1024),
        ("regex_extract", {"pattern": r"\d+", "text": "a12 b3"}, ["12", "3"]),
        ("encode_decode", {"operation": "base64_encode", "text": "你好"}, "5L2g5aW9"),
        ("encode_decode", {"operation": "url_decode", "text": "a%20b"}, "a b"),
    ],
)
async def test_builtin_results(name, args, expected):
    result = await execute_tool(builtin(name), args)
    assert result.success and result.output == expected


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "name,args",
    [
        ("json_extract", {"json_text": "{}", "path": "a.__class__()"}),
        ("date_calc", {"operation": "add", "date": "bad", "days": 1}),
        ("unit_convert", {"value": 2, "from_unit": "kg", "to_unit": "m"}),
        ("regex_extract", {"pattern": "[", "text": "abc"}),
        ("regex_extract", {"pattern": "x" * 201, "text": "abc"}),
        ("text_stats", {"text": "x" * 20001}),
        ("encode_decode", {"operation": "base64_decode", "text": "%%%"}),
        ("web_fetch", {"url": "http://127.0.0.1/"}),
    ],
)
async def test_builtin_rejects_invalid_or_unsafe_input(name, args):
    result = await execute_tool(builtin(name), args)
    assert not result.success and result.error


@pytest.mark.asyncio(loop_scope="session")
async def test_builtin_timeout_and_truncation_and_regex_deadline(monkeypatch):
    from src.modules.tool.builtins.registry import REGISTRY

    async def slow(*_args):
        await asyncio.sleep(1)

    monkeypatch.setattr(REGISTRY["text_stats"], "run", slow)
    monkeypatch.setattr(REGISTRY["text_stats"], "timeout", 0.01)
    assert not (await execute_tool(builtin("text_stats"), {"text": "abc"})).success
    result = await execute_tool(
        builtin("encode_decode", {"max_response_chars": 5}),
        {"operation": "url_encode", "text": "x" * 100},
    )
    assert result.success and len(result.output) <= 5 + len("[已截断]")
    result = await asyncio.wait_for(
        execute_tool(
            builtin("regex_extract"), {"pattern": "(a+)+$", "text": "a" * 10000 + "!"}
        ),
        1,
    )
    assert not result.success


@pytest.mark.asyncio(loop_scope="session")
async def test_web_fetch_extracts_text_and_blocks_redirect_and_large_body(monkeypatch):
    from ipaddress import ip_address
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "src.modules.tool.executor._resolve_public_ips",
        AsyncMock(return_value=[ip_address("93.184.216.34")]),
    )
    import httpx
    import respx

    with respx.mock as router:
        route = router.get("https://public.example/page").mock(
            return_value=httpx.Response(
                200, text="<html><script>secret()</script><p>hello</p></html>"
            )
        )
        result = await execute_tool(
            builtin("web_fetch"), {"url": "https://public.example/page"}
        )
        assert (
            result.success
            and "hello" in result.output
            and "secret" not in result.output
        )
        route.mock(
            return_value=httpx.Response(302, headers={"location": "http://127.0.0.1/"})
        )
        assert not (
            await execute_tool(
                builtin("web_fetch"), {"url": "https://public.example/page"}
            )
        ).success
        route.mock(return_value=httpx.Response(200, content=b"x" * (1024 * 1024 + 1)))
        assert not (
            await execute_tool(
                builtin("web_fetch"), {"url": "https://public.example/page"}
            )
        ).success


@pytest.mark.asyncio(loop_scope="session")
async def test_stats_empty_and_unicode_boundaries_and_builtin_schema():
    result = await execute_tool(builtin("text_stats"), {"text": ""})
    assert result.success and result.output == {
        "characters": 0,
        "non_whitespace": 0,
        "words": 0,
        "lines": 0,
        "paragraphs": 0,
    }
    result = await execute_tool(builtin("text_stats"), {"text": "你好 abc\n\nxyz"})
    assert result.output["words"] == 4 and result.output["paragraphs"] == 2
    result = await execute_tool(builtin("get_current_time"), {"timezone": "not/a-zone"})
    assert not result.success
    assert not (await execute_tool(builtin("knowledge_search"), {})).success
    assert (await execute_tool(builtin("knowledge_search"), {"query": "x"})).success
    assert not (await execute_tool(builtin("calculator"), {"expression": 5})).success
    assert not (
        await execute_tool(
            builtin("json_extract"), {"json_text": "[]", "path": "a[1000000]"}
        )
    ).success
    assert (
        await execute_tool(
            builtin("date_calc"), {"operation": "add", "date": "2024-02-28", "days": 1}
        )
    ).output == "2024-02-29"


@pytest.mark.asyncio(loop_scope="session")
async def test_sync_is_idempotent_and_preserves_disabled_status():
    from sqlalchemy import select

    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.builtins.registry import REGISTRY, sync_builtins
    from src.modules.tool.model import Tool

    async with AsyncSessionLocal() as db:
        assert await sync_builtins(db) == len(REGISTRY)
        await db.flush()
        tool = await db.scalar(select(Tool).where(Tool.name == "text_stats"))
        tool.status = "disabled"
        await db.commit()
        assert await sync_builtins(db) == 0
        assert tool.status == "disabled"


@pytest.mark.asyncio(loop_scope="session")
async def test_unified_executor_logs_validation_timeout_and_truncation(monkeypatch):
    from sqlalchemy import select

    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.builtins.registry import REGISTRY
    from src.modules.tool.model import ToolCallLog

    async with AsyncSessionLocal() as db:
        context = {"source": "tool_test", "db": db}
        bad = await execute_tool(builtin("text_stats"), {}, context)
        assert not bad.success and bad.logged

        async def slow(*args):
            await asyncio.sleep(1)

        monkeypatch.setattr(REGISTRY["text_stats"], "run", slow)
        monkeypatch.setattr(REGISTRY["text_stats"], "timeout", 0.01)
        timed = await execute_tool(builtin("text_stats"), {"text": "abc"}, context)
        assert not timed.success and timed.logged and "超时" in timed.error
        short = await execute_tool(
            builtin("encode_decode", {"max_response_chars": 4}),
            {"operation": "url_encode", "text": "hello"},
            context,
        )
        assert short.output == "hell[已截断]"
        await db.commit()
        logs = list(
            (await db.scalars(select(ToolCallLog).order_by(ToolCallLog.id))).all()
        )
        assert len(logs) == 3 and [log.success for log in logs] == [False, False, True]
        assert logs[-1].output == short.output


@pytest.mark.asyncio(loop_scope="session")
async def test_web_fetch_extracts_after_large_script_before_text(monkeypatch):
    from ipaddress import ip_address
    from unittest.mock import AsyncMock

    import httpx
    import respx

    monkeypatch.setattr(
        "src.modules.tool.executor._resolve_public_ips",
        AsyncMock(return_value=[ip_address("93.184.216.34")]),
    )
    with respx.mock as router:
        router.get("https://public.example/article").mock(
            return_value=httpx.Response(
                200, text="<script>" + ("x" * 30000) + "</script><p>正文</p>"
            )
        )
        result = await execute_tool(
            builtin("web_fetch"), {"url": "https://public.example/article"}
        )
        assert result.success and result.output == "正文"
