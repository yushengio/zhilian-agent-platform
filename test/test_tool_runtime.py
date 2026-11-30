import httpx
import pytest
import respx


def test_tool_function_definition_validation_rejects_bad_names_and_schemas():
    from src.modules.tool.executor import validate_function_definition

    with pytest.raises(ValueError):
        validate_function_definition(
            {
                "name": "天气查询",
                "description": "天气",
                "parameters": {"type": "object"},
            }
        )
    with pytest.raises(ValueError):
        validate_function_definition(
            {"name": "weather", "description": "天气", "parameters": {"type": "array"}}
        )
    with pytest.raises(ValueError):
        validate_function_definition(
            {
                "name": "weather",
                "description": "天气",
                "parameters": {
                    "type": "object",
                    "properties": {"x": {"type": "not-a-type"}},
                },
            }
        )


def test_calculator_allows_safe_arithmetic_and_rejects_python_execution():
    from src.modules.tool.builtins.calculator import calculate

    assert calculate("(1+2)*3") == "9"
    for expression in ("__import__('os')", "x.real", "abs(1)", "2 ** 101"):
        with pytest.raises(ValueError):
            calculate(expression)


@pytest.mark.asyncio(loop_scope="session")
async def test_http_executor_rejects_private_addresses_and_non_http_schemes(
    monkeypatch,
):
    from src.modules.tool.executor import execute_http_tool

    config = {
        "method": "GET",
        "url": "http://127.0.0.1/health",
        "headers": {},
        "timeout": 1000,
    }
    result = await execute_http_tool(config, {"parameters": {"type": "object"}}, {})
    assert result.success is False
    assert "\u7981\u6b62\u8bbf\u95ee\u5185\u7f51" in result.error
    config["url"] = "file:///etc/passwd"
    result = await execute_http_tool(config, {"parameters": {"type": "object"}}, {})
    assert result.success is False


@pytest.mark.asyncio(loop_scope="session")
async def test_http_executor_replaces_encoded_placeholders_and_sends_remaining_get_params(
    monkeypatch,
):
    from src.modules.tool.executor import execute_http_tool

    monkeypatch.setattr(
        "src.modules.tool.executor._resolve_public_ips",
        lambda _host: __import__("asyncio").sleep(
            0, result=[__import__("ipaddress").ip_address("93.184.216.34")]
        ),
    )
    definition = {
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}, "units": {"type": "string"}},
            "required": ["city", "units"],
        }
    }
    config = {
        "method": "GET",
        "url": "https://public.example/weather/{city}",
        "headers": {},
        "timeout": 1000,
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.get(
            "https://public.example/weather/New%20York", params={"units": "metric"}
        ).mock(return_value=httpx.Response(200, json={"temp": 12}))
        result = await execute_http_tool(
            config, definition, {"city": "New York", "units": "metric"}
        )
    assert result.success and result.output == {"temp": 12}
    assert route.called


@pytest.mark.asyncio(loop_scope="session")
async def test_http_executor_validates_arguments_truncates_and_rejects_redirects(
    monkeypatch,
):
    from src.modules.tool.executor import execute_http_tool

    monkeypatch.setattr(
        "src.modules.tool.executor._resolve_public_ips",
        lambda _host: __import__("asyncio").sleep(
            0, result=[__import__("ipaddress").ip_address("93.184.216.34")]
        ),
    )
    definition = {
        "parameters": {
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
            "additionalProperties": False,
        }
    }
    config = {
        "method": "POST",
        "url": "https://public.example/search",
        "headers": {},
        "timeout": 1000,
        "max_response_chars": 5,
    }
    with respx.mock(assert_all_called=False) as router:
        route = router.post("https://public.example/search").mock(
            return_value=httpx.Response(200, json={"ok": True})
        )
        invalid = await execute_http_tool(config, definition, {})
        assert not invalid.success and not route.called
        router.reset()
        route = router.post("https://public.example/search").mock(
            return_value=httpx.Response(200, text="abcdefgh")
        )
        truncated = await execute_http_tool(config, definition, {"q": "x"})
    assert truncated.success and truncated.output.endswith("[已截断]")
    config["max_response_chars"] = 50
    with respx.mock(assert_all_called=True) as router:
        router.get("https://public.example/search").mock(
            return_value=httpx.Response(302, headers={"location": "http://127.0.0.1"})
        )
        redirected = await execute_http_tool(
            {**config, "method": "GET"}, {"parameters": {"type": "object"}}, {}
        )
    assert not redirected.success and "状态码 302" in redirected.error


@pytest.mark.asyncio(loop_scope="session")
async def test_http_executor_blocks_private_dns_and_enforces_body_limit(monkeypatch):
    from src.modules.tool.executor import execute_http_tool

    monkeypatch.setattr(
        "src.modules.tool.executor._resolve_public_ips",
        lambda _host: __import__("asyncio").sleep(
            0, result=[__import__("ipaddress").ip_address("10.0.0.8")]
        ),
    )
    config = {
        "method": "GET",
        "url": "https://rebound.example/data",
        "headers": {},
        "timeout": 1000,
    }
    result = await execute_http_tool(config, {"parameters": {"type": "object"}}, {})
    assert not result.success and "\u7981\u6b62\u8bbf\u95ee\u5185\u7f51" in result.error

    monkeypatch.setattr(
        "src.modules.tool.executor._resolve_public_ips",
        lambda _host: __import__("asyncio").sleep(
            0, result=[__import__("ipaddress").ip_address("93.184.216.34")]
        ),
    )
    config["url"] = "https://public.example/large"
    with respx.mock(assert_all_called=True) as router:
        router.get("https://public.example/large").mock(
            return_value=httpx.Response(200, content=b"x" * (1024 * 1024 + 1))
        )
        result = await execute_http_tool(config, {"parameters": {"type": "object"}}, {})
    assert not result.success and "1MB" in result.error


@pytest.mark.asyncio(loop_scope="session")
async def test_allow_private_setting_is_an_explicit_local_override(monkeypatch):
    from src.core.config import get_settings
    from src.modules.tool.executor import execute_http_tool

    monkeypatch.setenv("TOOL_HTTP_ALLOW_PRIVATE", "true")
    get_settings.cache_clear()
    config = {
        "method": "GET",
        "url": "http://127.0.0.1/health",
        "headers": {},
        "timeout": 1000,
    }
    with respx.mock(assert_all_called=True) as router:
        router.get("http://127.0.0.1/health").mock(
            return_value=httpx.Response(200, json={"status": "ok"})
        )
        result = await execute_http_tool(config, {"parameters": {"type": "object"}}, {})
    assert result.success
    monkeypatch.delenv("TOOL_HTTP_ALLOW_PRIVATE", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio(loop_scope="session")
async def test_tool_service_rejects_builtin_creation_and_encrypts_secret_headers():
    from src.core.exceptions import BizException
    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.schema import FunctionDefinitionSchema, ToolCreate, ToolUpdate
    from src.modules.tool.service import ToolService
    from src.utils.crypto_utils import decrypt

    definition = FunctionDefinitionSchema(
        name="weather", description="look up weather", parameters={"type": "object"}
    )
    async with AsyncSessionLocal() as db:
        service = ToolService(db)
        with pytest.raises(BizException):
            await service.create_tool(
                ToolCreate(
                    name="custom", type="builtin", function_definition=definition
                )
            )
        tool = await service.create_tool(
            ToolCreate(
                name="http weather",
                type="http_api",
                description="weather API",
                config={
                    "method": "GET",
                    "url": "https://example.com",
                    "headers": {"X-Api-Key": "secret-value"},
                },
                function_definition=definition,
            )
        )
        stored = await service.repo.get_by_name("http weather")
        assert stored.config["headers"]["X-Api-Key"] != "secret-value"
        assert decrypt(stored.config["headers"]["X-Api-Key"]) == "secret-value"
        assert tool.config["headers"]["X-Api-Key"] == "******"
        cipher = stored.config["headers"]["X-Api-Key"]
        await service.update_tool(
            tool.id,
            ToolUpdate(
                config={
                    "method": "GET",
                    "url": "https://example.com",
                    "timeout": 10000,
                    "headers": {"X-Api-Key": "******"},
                }
            ),
        )
        assert stored.config["headers"]["X-Api-Key"] == cipher
        with pytest.raises(BizException):
            await service.create_tool(
                ToolCreate(
                    name="second weather",
                    type="http_api",
                    description="duplicate function",
                    config={"method": "GET", "url": "https://example.com"},
                    function_definition=definition,
                )
            )
        await db.rollback()


@pytest.mark.asyncio(loop_scope="session")
async def test_tool_statistics_aggregate_recent_logs():
    from datetime import datetime, timedelta, timezone

    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.model import Tool, ToolCallLog
    from src.modules.tool.service import ToolService

    async with AsyncSessionLocal() as db:
        tool = Tool(
            name="stats-tool",
            type="http_api",
            status="disabled",
            function_definition={
                "name": "stats",
                "description": "stats",
                "parameters": {"type": "object"},
            },
        )
        db.add(tool)
        await db.flush()
        db.add_all(
            [
                ToolCallLog(
                    tool_id=tool.id,
                    tool_name=tool.name,
                    source="tool_test",
                    arguments={},
                    output="ok",
                    success=True,
                    latency_ms=10,
                ),
                ToolCallLog(
                    tool_id=tool.id,
                    tool_name=tool.name,
                    source="tool_test",
                    arguments={},
                    output="error",
                    success=False,
                    latency_ms=30,
                ),
                ToolCallLog(
                    tool_id=tool.id,
                    tool_name=tool.name,
                    source="tool_test",
                    arguments={},
                    output="old",
                    success=True,
                    latency_ms=100,
                    created_at=(datetime.now(timezone.utc) - timedelta(days=8)).replace(
                        tzinfo=None
                    ),
                ),
            ]
        )
        await db.flush()
        stats = await ToolService(db)._stats([tool.id])
        assert stats[tool.id] == {
            "call_count_7d": 2,
            "success_rate": 50.0,
            "avg_latency": 20,
        }


@pytest.mark.asyncio(loop_scope="session")
async def test_builtin_tool_cannot_be_renamed_reconfigured_or_deleted():
    from src.core.exceptions import BizException
    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.model import Tool
    from src.modules.tool.schema import ToolUpdate
    from src.modules.tool.service import ToolService

    async with AsyncSessionLocal() as db:
        tool = Tool(
            name="immutable-builtin",
            type="builtin",
            status="enabled",
            function_definition={
                "name": "immutable",
                "description": "x",
                "parameters": {"type": "object"},
            },
        )
        db.add(tool)
        await db.flush()
        service = ToolService(db)
        with pytest.raises(BizException):
            await service.update_tool(tool.id, ToolUpdate(name="renamed"))
        with pytest.raises(BizException):
            await service.update_tool(
                tool.id, ToolUpdate(config={"url": "https://example.com"})
            )
        with pytest.raises(BizException):
            await service.delete_tool(tool.id)


@pytest.mark.asyncio(loop_scope="session")
async def test_tool_test_api_executes_calculator_and_blocks_localhost(client):
    from src.infra.database import AsyncSessionLocal
    from src.modules.tool.builtins.registry import BUILTINS
    from src.modules.tool.model import Tool
    from test.test_contract_consistency import contract_admin_headers

    async with AsyncSessionLocal() as db:
        calculator = Tool(
            name="calculator",
            type="builtin",
            status="disabled",
            description=BUILTINS["calculator"]["description"],
            function_definition={"name": "calculator", **BUILTINS["calculator"]},
        )
        private_http = Tool(
            name="api-private-http",
            type="http_api",
            status="disabled",
            config={
                "method": "GET",
                "url": "http://127.0.0.1:8080/health",
                "headers": {},
                "timeout": 1000,
            },
            function_definition={
                "name": "local_health",
                "description": "local health",
                "parameters": {"type": "object"},
            },
        )
        db.add_all([calculator, private_http])
        await db.flush()
        calculator_id, private_id = calculator.id, private_http.id
        await db.commit()
    headers = await contract_admin_headers()
    result = await client.post(
        f"/api/v1/tools/{calculator_id}/test",
        headers=headers,
        json={"input": {"expression": "(1+2)*3"}},
    )
    assert result.json()["data"]["success"] is True, result.json()
    assert result.json()["data"]["output"] == "9"
    blocked = await client.post(
        f"/api/v1/tools/{private_id}/test", headers=headers, json={"input": {}}
    )
    assert blocked.json()["data"]["success"] is False
    assert "\u7981\u6b62\u8bbf\u95ee\u5185\u7f51" in blocked.json()["data"]["error"]
