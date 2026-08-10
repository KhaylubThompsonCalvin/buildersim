"""Whitelist AST expression evaluator for assembly pack formulas.

eval() and exec() are never used. Anything not explicitly permitted raises
ExpressionError at compile time, so a malformed pack fails at load rather
than mid-bid.
"""
from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from decimal import Decimal, DivisionByZero, InvalidOperation

MAX_EXPONENT = 32


class ExpressionError(ValueError):
    """Raised for any expression that is unparseable, unsafe, or invalid."""


def _d(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


ALLOWED_FUNCS = {
    "ceil": lambda x: Decimal(math.ceil(_d(x))),
    "floor": lambda x: Decimal(math.floor(_d(x))),
    "round": lambda x, n=0: round(_d(x), int(n)),
    "min": lambda *a: min(_d(v) for v in a),
    "max": lambda *a: max(_d(v) for v in a),
    "abs": lambda x: abs(_d(x)),
    "sqrt": lambda x: _d(x).sqrt(),
}

ALLOWED_NODES = (
    ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.UnaryOp,
    ast.Call, ast.Compare, ast.IfExp,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.UAdd, ast.USub,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)

_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}

_CMPOPS = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
}


@dataclass(frozen=True)
class CompiledExpr:
    source: str
    tree: ast.Expression
    names: frozenset[str]

    def evaluate(self, values: dict[str, Decimal]) -> Decimal:
        missing = self.names - set(values)
        if missing:
            raise ExpressionError(f"missing values {sorted(missing)} for {self.source!r}")
        try:
            return _eval_node(self.tree.body, values)
        except (DivisionByZero, ZeroDivisionError) as exc:
            raise ExpressionError(f"division by zero in {self.source!r}") from exc
        except InvalidOperation as exc:
            raise ExpressionError(f"invalid operation in {self.source!r}: {exc}") from exc


def compile_expr(src: str, allowed_names: set[str]) -> CompiledExpr:
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"cannot parse {src!r}: {exc}") from exc

    used: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise ExpressionError(f"{type(node).__name__} is not permitted in {src!r}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_FUNCS:
                raise ExpressionError(f"disallowed call in {src!r}")
            if node.keywords:
                raise ExpressionError(f"keyword arguments are not permitted in {src!r}")
        elif isinstance(node, ast.Name):
            if node.id in ALLOWED_FUNCS:
                continue
            if node.id not in allowed_names:
                raise ExpressionError(f"unknown name {node.id!r} in {src!r}")
            used.add(node.id)
        elif isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ExpressionError(f"only numeric literals are permitted in {src!r}")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            right = node.right
            if not isinstance(right, ast.Constant) or abs(right.value) > MAX_EXPONENT:
                raise ExpressionError(f"exponent must be a constant <= {MAX_EXPONENT} in {src!r}")

    return CompiledExpr(source=src, tree=tree, names=frozenset(used))


def _eval_node(node: ast.AST, values: dict[str, Decimal]) -> Decimal:
    if isinstance(node, ast.Constant):
        return _d(node.value)
    if isinstance(node, ast.Name):
        return _d(values[node.id])
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, values)
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp):
        return _BINOPS[type(node.op)](
            _eval_node(node.left, values), _eval_node(node.right, values)
        )
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, values)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval_node(comparator, values)
            if not _CMPOPS[type(op)](left, right):
                return Decimal(0)
            left = right
        return Decimal(1)
    if isinstance(node, ast.IfExp):
        chosen = node.body if _eval_node(node.test, values) else node.orelse
        return _eval_node(chosen, values)
    if isinstance(node, ast.Call):
        args = [_eval_node(a, values) for a in node.args]
        return _d(ALLOWED_FUNCS[node.func.id](*args))
    raise ExpressionError(f"unhandled node {type(node).__name__}")
