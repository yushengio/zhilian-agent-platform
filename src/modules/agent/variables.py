"""受限提示词变量；不执行表达式，不记录变量值。"""

import math
import re
from typing import Annotated

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StringConstraints

from src.core.exceptions import BizException
from src.modules.prompt.schema import PromptVariableSchema

VariableValue = (
    Annotated[str, StringConstraints(max_length=2000)]
    | StrictInt
    | StrictFloat
    | StrictBool
)
RequestVariables = Annotated[dict[str, VariableValue], Field(max_length=20)]
PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def resolve_variables(
    definitions: list[PromptVariableSchema], supplied: dict | None
) -> dict:
    supplied = supplied or {}
    names = {v.name for v in definitions}
    if supplied.keys() - names:
        raise BizException(code=45010, message="请求含未定义的变量名")
    result = {}
    for variable in definitions:
        value = supplied.get(variable.name, variable.default_value)
        if value is None:
            if variable.required:
                raise BizException(code=45010, message=f"缺少必填变量 {variable.name}")
            continue
        valid = True
        if variable.type == "number":
            try:
                if isinstance(value, bool):
                    raise ValueError
                value = float(value)
                if not math.isfinite(value):
                    raise ValueError
                if value.is_integer():
                    value = int(value)
            except (TypeError, ValueError, OverflowError):
                valid = False
        elif variable.type == "boolean":
            if isinstance(value, str) and value.lower() in {"true", "false"}:
                value = value.lower() == "true"
            elif type(value) is not bool:
                valid = False
        elif not isinstance(value, str):
            valid = False
        if not valid:
            raise BizException(
                code=45010, message=f"变量 {variable.name} 类型不符（{variable.type}）"
            )
        result[variable.name] = value
    return result


def render_prompt(
    template: str, values: dict, names: set[str] | None = None
) -> tuple[str, list[str]]:
    names = set(values) if names is None else names
    unknown = set()

    def replace(match):
        name = match.group(1)
        if name not in names:
            unknown.add(name)
            return match.group(0)
        value = values.get(name, "")
        return str(value).lower() if isinstance(value, bool) else str(value)

    return PLACEHOLDER.sub(replace, template), sorted(unknown)


def prepare_variables(
    template: str, definitions: list[PromptVariableSchema], supplied: dict | None
):
    values = resolve_variables(definitions, supplied)
    if not definitions:
        return template, None, []
    rendered, warnings = render_prompt(template, values, {v.name for v in definitions})
    return rendered, values, warnings
