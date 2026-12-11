import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from src.core.url_utils import _resolve_public_ips, validate_http_url
from src.utils.crypto_utils import decrypt

_FUNCTION_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_-]+)\}")


@dataclass
class ToolExecutionResult:
    success: bool
    output: Any = None
    error: str | None = None
    latency_ms: int = 0
    logged: bool = False


def validate_function_definition(definition: dict) -> dict:
    if not isinstance(definition, dict):
        raise ValueError("function_definition 必须是对象")
    name = definition.get("name")
    description = definition.get("description")
    parameters = definition.get("parameters")
    if not isinstance(name, str) or not _FUNCTION_NAME.fullmatch(name):
        raise ValueError("函数名只允许字母、数字、下划线和连字符，长度为 1 到 64")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("函数描述不能为空")
    if not isinstance(parameters, dict) or parameters.get("type") != "object":
        raise ValueError("parameters.type 必须为 object")
    try:
        Draft202012Validator.check_schema(parameters)
    except SchemaError as exc:
        raise ValueError("parameters 不是有效的 JSON Schema") from exc
    return definition


def validate_arguments(parameters: dict, arguments: dict) -> None:
    errors = sorted(
        Draft202012Validator(parameters).iter_errors(arguments),
        key=lambda item: list(item.path),
    )
    if errors:
        raise ValueError(errors[0].message)


def validate_http_config(config: dict | None) -> dict:
    config = config or {}
    method = str(config.get("method", "GET")).upper()
    if method not in {"GET", "DELETE", "POST", "PUT", "PATCH"}:
        raise ValueError("不支持的 HTTP 方法")
    url = config.get("url")
    if not isinstance(url, str) or not url:
        raise ValueError("HTTP 工具必须配置 URL")
    timeout = int(config.get("timeout", 10000))
    max_chars = int(config.get("max_response_chars", 4000))
    if not 1000 <= timeout <= 30000:
        raise ValueError("timeout 必须在 1000 到 30000 毫秒之间")
    if not 1 <= max_chars <= 20000:
        raise ValueError("max_response_chars 必须在 1 到 20000 之间")
    headers = config.get("headers", {})
    if not isinstance(headers, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in headers.items()
    ):
        raise ValueError("headers 必须是字符串键值对象")
    return {
        **config,
        "method": method,
        "timeout": timeout,
        "max_response_chars": max_chars,
        "headers": headers,
    }


async def _validate_url(url: str) -> None:
    await validate_http_url(url, resolver=_resolve_public_ips)


def _prepare_url(config_url: str, arguments: dict) -> tuple[str, set[str]]:
    consumed: set[str] = set()

    def substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in arguments:
            raise ValueError(f"URL 缺少参数: {name}")
        consumed.add(name)
        return quote(str(arguments[name]), safe="")

    return _PLACEHOLDER.sub(substitute, config_url), consumed


def _decrypt_headers(headers: dict | None) -> dict[str, str]:
    result = {}
    for name, value in (headers or {}).items():
        try:
            result[name] = decrypt(value)
        except Exception:
            result[name] = value
    return result


async def execute_http_tool(
    config: dict, function_definition: dict, arguments: dict, *, response_transform=None
) -> ToolExecutionResult:
    started = time.perf_counter()
    try:
        parameters = (function_definition or {}).get("parameters", {"type": "object"})
        validate_arguments(parameters, arguments)
        method = str(config.get("method", "GET")).upper()
        if method not in {"GET", "DELETE", "POST", "PUT", "PATCH"}:
            raise ValueError("不支持的 HTTP 方法")
        timeout_ms = int(config.get("timeout", 10000))
        if not 1000 <= timeout_ms <= 30000:
            raise ValueError("timeout 必须在 1000 到 30000 毫秒之间")
        max_chars = min(20000, max(1, int(config.get("max_response_chars", 4000))))
        url, consumed = _prepare_url(str(config.get("url", "")), arguments)
        await _validate_url(url)
        remaining = {
            key: value for key, value in arguments.items() if key not in consumed
        }
        kwargs: dict = {
            "headers": _decrypt_headers(config.get("headers")),
            "timeout": timeout_ms / 1000,
        }
        if method in {"GET", "DELETE"}:
            kwargs["params"] = remaining
        elif config.get("body_template"):
            template = config["body_template"]
            if isinstance(template, str):
                kwargs["json"] = json.loads(template.format_map(arguments))
            else:
                kwargs["json"] = template
        else:
            kwargs["json"] = remaining
        async with httpx.AsyncClient(
            follow_redirects=False, timeout=timeout_ms / 1000
        ) as client:
            async with client.stream(method, url, **kwargs) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 1024 * 1024:
                        raise ValueError("HTTP 响应超过 1MB 限制")
                if not 200 <= response.status_code < 300:
                    raise ValueError(f"HTTP 请求失败，状态码 {response.status_code}")
                text = body.decode(response.encoding or "utf-8", errors="replace")
        if response_transform is not None:
            output = await asyncio.to_thread(response_transform, text)
        else:
            try:
                output = json.loads(text)
            except (ValueError, json.JSONDecodeError):
                output = text
        serialized = (
            output
            if isinstance(output, str)
            else json.dumps(output, ensure_ascii=False)
        )
        if len(serialized) > max_chars:
            serialized = serialized[:max_chars] + "[已截断]"
            output = serialized
        return ToolExecutionResult(
            True, output=output, latency_ms=int((time.perf_counter() - started) * 1000)
        )
    except Exception as exc:
        return ToolExecutionResult(
            False,
            error=str(exc)[:500],
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


async def execute_tool(
    tool, arguments: dict, ctx: dict | None = None
) -> ToolExecutionResult:
    from src.modules.tool.builtins.registry import REGISTRY, run_builtin

    started = time.perf_counter()
    ctx = ctx or {}
    config = tool.config or {}
    try:
        validate_arguments(
            (tool.function_definition or {}).get("parameters", {"type": "object"}),
            arguments,
        )
        timeout = (
            REGISTRY[tool.name].timeout
            if tool.type == "builtin"
            else int(config.get("timeout", 10000)) / 1000
        )
        async with asyncio.timeout(timeout):
            if tool.type == "http_api":
                result = await execute_http_tool(
                    config, tool.function_definition or {}, arguments
                )
            elif tool.type == "builtin":
                result = ToolExecutionResult(
                    True, output=await run_builtin(tool.name, arguments, ctx)
                )
            elif tool.type == "db_query":
                from src.modules.tool.db_query import execute_db_query

                result = ToolExecutionResult(
                    True,
                    output=await execute_db_query(
                        config, tool.function_definition, arguments, ctx
                    ),
                )
            else:
                raise ValueError("不支持的工具类型")
        if result.success:
            serialized = (
                result.output
                if isinstance(result.output, str)
                else json.dumps(result.output, ensure_ascii=False, default=str)
            )
            max_chars = min(20000, max(1, int(config.get("max_response_chars", 4000))))
            if len(serialized) > max_chars:
                result.output = serialized[:max_chars] + "[已截断]"
    except TimeoutError:
        result = ToolExecutionResult(False, error="工具执行超时")
    except Exception as exc:
        result = ToolExecutionResult(False, error=str(exc)[:500])
    result.latency_ms = int((time.perf_counter() - started) * 1000)
    if ctx.get("source"):
        from src.modules.tool.logging import write_tool_log

        await write_tool_log(tool, arguments, result, ctx)
        result.logged = True
    return result
