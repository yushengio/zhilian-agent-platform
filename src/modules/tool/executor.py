import asyncio
import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from src.core.config import get_settings
from src.utils.crypto_utils import decrypt

_FUNCTION_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_-]+)\}")
_METADATA_IPS = {"169.254.169.254", "100.100.100.200"}


@dataclass
class ToolExecutionResult:
    success: bool
    output: Any = None
    error: str | None = None
    latency_ms: int = 0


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


async def _resolve_public_ips(
    hostname: str,
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        return await asyncio.to_thread(_resolve_public_ips_sync, hostname)
    except OSError as exc:
        raise ValueError("无法解析目标主机") from exc


def _resolve_public_ips_sync(
    hostname: str,
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    addresses = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    return [ipaddress.ip_address(item[4][0].split("%", 1)[0]) for item in addresses]


async def _validate_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("只允许访问 http 或 https 地址")
    if get_settings().TOOL_HTTP_ALLOW_PRIVATE:
        return
    host = parts.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("禁止访问内网地址")
    try:
        literal = ipaddress.ip_address(host)
        ips = [literal]
    except ValueError:
        ips = await _resolve_public_ips(host)
    for address in ips:
        if (address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10")) or str(address) in _METADATA_IPS or any(
            (
                address.is_private,
                address.is_loopback,
                address.is_link_local,
                address.is_reserved,
                address.is_multicast,
            )
        ):
            raise ValueError("禁止访问内网地址")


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
    config: dict, function_definition: dict, arguments: dict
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
    if tool.type == "http_api":
        return await execute_http_tool(
            tool.config or {}, tool.function_definition or {}, arguments
        )
    if tool.type == "builtin":
        from src.modules.tool.builtins.registry import run_builtin

        try:
            validate_arguments(
                (tool.function_definition or {}).get("parameters", {"type": "object"}),
                arguments,
            )
            output = await run_builtin(tool.name, arguments, ctx or {})
            return ToolExecutionResult(True, output=output)
        except Exception as exc:
            return ToolExecutionResult(False, error=str(exc)[:500])
    return ToolExecutionResult(False, error="不支持的工具类型")
