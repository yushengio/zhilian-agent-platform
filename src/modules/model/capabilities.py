def normalize_capabilities(values: list[str]) -> list[str]:
    """兼容旧页面写入的别名，所有新读写使用统一能力编码。"""
    return list(
        dict.fromkeys(
            "function_call" if item == "function_calling" else item for item in values
        )
    )
