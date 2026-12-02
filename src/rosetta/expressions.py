import ast
import math
import operator
from collections.abc import Callable, Mapping

_BINARY: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
}
_ALLOWED = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Name,
    ast.Constant,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.USub,
    ast.UAdd,
)


class ExpressionError(ValueError):
    pass


def parse_expression(text: str) -> ast.expr:
    """Parse arithmetic over named figures: + - * /, parentheses, numbers and names only."""
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as error:
        raise ExpressionError(f"'{text}' is not a valid expression: {error.msg}") from error
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            raise ExpressionError(
                f"'{text}' uses {type(node).__name__}; only + - * /, parentheses, numbers "
                "and figure names are allowed"
            )
        if isinstance(node, ast.Constant) and (
            isinstance(node.value, bool) or not isinstance(node.value, int | float)
        ):
            raise ExpressionError(f"'{text}' contains {node.value!r}, which is not a number")
    return tree.body


def names_in(text: str) -> list[str]:
    """The figure names an expression reads, in order of first appearance."""
    names = [node.id for node in ast.walk(parse_expression(text)) if isinstance(node, ast.Name)]
    return list(dict.fromkeys(names))


def evaluate(text: str, values: Mapping[str, float]) -> float:
    """Compute the expression; a division by zero gives NaN, shown as a missing figure."""

    def visit(node: ast.expr) -> float:
        match node:
            case ast.Constant(value=int() | float() as value):
                return float(value)
            case ast.Name(id=name):
                if name not in values:
                    raise ExpressionError(f"'{text}' reads unknown figure '{name}'")
                return float(values[name])
            case ast.UnaryOp(op=ast.USub(), operand=operand):
                return -visit(operand)
            case ast.UnaryOp(op=ast.UAdd(), operand=operand):
                return visit(operand)
            case ast.BinOp(left=left, op=ast.Div(), right=right):
                divisor = visit(right)
                return math.nan if divisor == 0 else visit(left) / divisor
            case ast.BinOp(left=left, op=op, right=right):
                return _BINARY[type(op)](visit(left), visit(right))
        raise ExpressionError(f"'{text}' cannot be computed")

    return visit(parse_expression(text))


def rename(text: str, names: Mapping[str, str]) -> str:
    """Rewrite an expression with some figure names replaced."""

    class Renamer(ast.NodeTransformer):
        def visit_Name(self, node: ast.Name) -> ast.Name:
            return ast.Name(id=names.get(node.id, node.id), ctx=node.ctx)

    return ast.unparse(Renamer().visit(parse_expression(text)))
