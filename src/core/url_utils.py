import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from src.core.config import get_settings

_METADATA_IPS = {"169.254.169.254", "100.100.100.200"}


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


async def validate_http_url(url: str, *, allow_private: bool = False, resolver=None) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("只允许访问 http 或 https 地址")
    if allow_private or get_settings().TOOL_HTTP_ALLOW_PRIVATE:
        return
    host = parts.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("禁止访问内网地址")
    try:
        literal = ipaddress.ip_address(host)
        ips = [literal]
    except ValueError:
        ips = await (resolver or _resolve_public_ips)(host)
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
