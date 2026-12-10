from datetime import datetime
from zoneinfo import ZoneInfo

from .base import Builtin, parameters


class CurrentTime(Builtin):
    name = "get_current_time"
    description = "返回指定 IANA 时区的当前日期时间和星期。"
    parameters = parameters(
        {"timezone": {"type": "string", "maxLength": 100, "default": "Asia/Shanghai"}}
    )

    async def run(self, args, ctx):
        zone = args.get("timezone", "Asia/Shanghai")
        now = datetime.now(ZoneInfo(zone))
        return {
            "timezone": zone,
            "datetime": now.isoformat(),
            "weekday": now.strftime("%A"),
        }
