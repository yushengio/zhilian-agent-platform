def csv_safe(value):
    """阻止电子表格把不可信文本解释为公式。"""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value
