"""内置工具统一契约；执行器统一负责校验、超时和日志。"""


class Builtin:
    timeout = 5.0
    name: str
    description: str
    parameters: dict

    @property
    def definition(self):
        return {"description": self.description, "parameters": self.parameters}


def parameters(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }
