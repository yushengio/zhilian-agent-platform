import ipaddress

from src.core.config import get_settings
from src.core.url_utils import _resolve_public_ips


async def addresses(host):
    try:
        return {ipaddress.ip_address(host)}
    except ValueError:
        return set(await _resolve_public_ips(host))


async def validate_address(host, port, database):
    settings = get_settings()
    target_host = host.lower().rstrip(".")
    platform_host = settings.DB_HOST.lower().rstrip(".")
    # 更名前的开发库也必须继续禁止，避免品牌变更削弱数据隔离。
    if database.lower() in {"zhilian", "chenguang"}:
        raise ValueError("禁止查询平台开发数据库")
    ips = await addresses(target_host)
    if not ips:
        raise ValueError("数据源没有可用地址")
    if port == settings.DB_PORT and database.lower() == settings.DB_NAME.lower():
        if target_host == platform_host or ips.intersection(
            await addresses(platform_host)
        ):
            raise ValueError("禁止查询平台自身数据库")
    if not settings.TOOL_DB_ALLOW_PRIVATE:
        if (
            target_host == "localhost"
            or target_host.endswith(".localhost")
            or any(not ip.is_global for ip in ips)
        ):
            raise ValueError("禁止访问内网数据源")
