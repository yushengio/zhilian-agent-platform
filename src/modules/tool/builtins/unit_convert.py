import math

from .base import Builtin, parameters


class UnitConvert(Builtin):
    name = "unit_convert"
    description = "同维度单位换算：长度 mm/cm/m/km/in/ft；重量 g/kg/lb；温度 C/F/K；数据 B/KB/MB/GB/KiB/MiB/GiB。"
    parameters = parameters(
        {
            "value": {"type": "number"},
            "from_unit": {"type": "string", "maxLength": 10},
            "to_unit": {"type": "string", "maxLength": 10},
        },
        ["value", "from_unit", "to_unit"],
    )

    async def run(self, args, ctx):
        value, a, b = args["value"], args["from_unit"], args["to_unit"]
        groups = [
            {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "in": 0.0254, "ft": 0.3048},
            {"g": 0.001, "kg": 1, "lb": 0.45359237},
            {
                "B": 1,
                "KB": 1000,
                "MB": 1000000,
                "GB": 1000000000,
                "KiB": 1024,
                "MiB": 1048576,
                "GiB": 1073741824,
            },
        ]
        if a in {"C", "F", "K"} and b in {"C", "F", "K"}:
            c = (
                (value - 32) * 5 / 9
                if a == "F"
                else value - 273.15
                if a == "K"
                else value
            )
            result = c * 9 / 5 + 32 if b == "F" else c + 273.15 if b == "K" else c
        else:
            group = next((g for g in groups if a in g and b in g), None)
            if group is None:
                raise ValueError("单位未知或维度不同")
            result = value * group[a] / group[b]
        if not math.isfinite(result):
            raise ValueError("结果必须为有限数")
        return result
