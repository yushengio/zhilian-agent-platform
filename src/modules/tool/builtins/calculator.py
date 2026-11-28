import ast
import math
import operator


_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _evaluate(node):
    if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
        if isinstance(node.value, float) and not math.isfinite(node.value):
            raise ValueError("数值必须是有限数值")
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left = _evaluate(node.left)
        right = _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("幂运算指数绝对值不能超过 100")
        value = _BINARY[type(node.op)](left, right)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("计算结果必须是有限数值")
        return value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_evaluate(node.operand))
    raise ValueError("表达式包含不允许的运算")


def calculate(expression: str) -> str:
    if len(expression) > 1000:
        raise ValueError("算术表达式过长")
    try:
        tree = ast.parse(expression, mode="eval")
        result = _evaluate(tree.body)
    except (SyntaxError, ZeroDivisionError, OverflowError, ValueError) as exc:
        raise ValueError("算术表达式无效") from exc
    output = str(result)
    if len(output) > 1000:
        raise ValueError("计算结果超过 1000 个字符")
    return output
