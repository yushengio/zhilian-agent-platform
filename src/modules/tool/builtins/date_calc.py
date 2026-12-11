from datetime import date, timedelta

from .base import Builtin, parameters


class DateCalc(Builtin):
    name = "date_calc"
    description = "对 ISO 日期加减天数、计算另一日期减本日期的天数或星期（周一=1）。"
    parameters = parameters(
        {
            "operation": {"enum": ["add", "diff", "weekday"]},
            "date": {"type": "string", "maxLength": 10},
            "days": {"type": "integer", "minimum": -365000, "maximum": 365000},
            "other_date": {"type": "string", "maxLength": 10},
        },
        ["operation", "date"],
    )

    async def run(self, args, ctx):
        day = date.fromisoformat(args["date"])
        if args["operation"] == "add":
            return (day + timedelta(days=args["days"])).isoformat()
        if args["operation"] == "diff":
            return (date.fromisoformat(args["other_date"]) - day).days
        return day.isoweekday()
