from ipaddress import ip_address

from fastapi import Request

from src.core.config import get_settings


def get_client_ip(request: Request) -> str:
    """仅显式信任代理时使用最靠近服务端的转发地址。"""
    if get_settings().TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded.strip():
            try:
                return str(ip_address(forwarded.split(",")[-1].strip()))
            except ValueError:
                pass
    return request.client.host if request.client else "unknown"
