import ast
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_UP,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from types import MappingProxyType
from typing import Any

from motif.agent.blocks.common import BlockInvalid

MODULE = "blocks/calculate/service.py"

type Number = Decimal | int | str
MAX_EXPRESSION_LENGTH = 500
MAX_DEPTH = 64
PRECISION = 28


class CalculationInvalid(BlockInvalid): ...


@dataclass(frozen=True)
class Scope:
    source: str
    variables: Mapping[str, Decimal]
    arithmetic: Context


def refused(target: str, reason: str) -> CalculationInvalid:
    return CalculationInvalid(f"{MODULE}: {target}: {reason}")


def exact_number(value: Any, arithmetic: Context) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, Decimal | int | str):
        return None
    try:
        number = arithmetic.create_decimal(value)
    except DecimalException:
        return None
    return number if number.is_finite() else None


def exact_variables(variables: Mapping[str, Any], arithmetic: Context) -> dict[str, Decimal]:
    numbers: dict[str, Decimal] = {}
    for name, value in variables.items():
        number = exact_number(value, arithmetic)
        if number is None:
            raise refused(
                "variables", f"'{name}' must be a finite Decimal, an int, or a numeric string"
            )
        numbers[name] = number
    return numbers


type Function = Callable[[Context, Sequence[Decimal]], Decimal]


def rounding_to_places(name: str, rounding: str) -> Function:
    def rounded(arithmetic: Context, arguments: Sequence[Decimal]) -> Decimal:
        if not 1 <= len(arguments) <= 2:
            raise refused("expression", f"{name} takes a number and an optional number of places")
        places = arguments[1] if len(arguments) == 2 else Decimal(0)
        if places != places.to_integral_value():
            raise refused("expression", f"{name} takes a whole number of places")
        unit = arithmetic.scaleb(Decimal(1), arithmetic.minus(places))
        return arguments[0].quantize(unit, rounding=rounding, context=arithmetic)

    return rounded


def absolute(arithmetic: Context, arguments: Sequence[Decimal]) -> Decimal:
    if len(arguments) != 1:
        raise refused("expression", "abs takes exactly one number")
    return arithmetic.abs(arguments[0])


def smallest(arithmetic: Context, arguments: Sequence[Decimal]) -> Decimal:
    if not arguments:
        raise refused("expression", "min takes at least one number")
    return min(arguments)


def largest(arithmetic: Context, arguments: Sequence[Decimal]) -> Decimal:
    if not arguments:
        raise refused("expression", "max takes at least one number")
    return max(arguments)


def raised(arithmetic: Context, base: Decimal, exponent: Decimal) -> Decimal:
    if base.is_zero() and exponent < 0:
        raise DivisionByZero
    return arithmetic.power(base, exponent)


BINARY_OPERATIONS: Mapping[type[ast.operator], Callable[[Context, Decimal, Decimal], Decimal]] = (
    MappingProxyType(
        {
            ast.Add: Context.add,
            ast.Sub: Context.subtract,
            ast.Mult: Context.multiply,
            ast.Div: Context.divide,
            ast.Pow: raised,
        }
    )
)
UNARY_OPERATIONS: Mapping[type[ast.unaryop], Callable[[Context, Decimal], Decimal]] = (
    MappingProxyType(
        {
            ast.UAdd: Context.plus,
            ast.USub: Context.minus,
        }
    )
)
FUNCTIONS: Mapping[str, Function] = MappingProxyType(
    {
        "round": rounding_to_places("round", ROUND_HALF_UP),
        "floor": rounding_to_places("floor", ROUND_FLOOR),
        "ceil": rounding_to_places("ceil", ROUND_CEILING),
        "trunc": rounding_to_places("trunc", ROUND_DOWN),
        "abs": absolute,
        "min": smallest,
        "max": largest,
    }
)


def literal(node: ast.Constant, scope: Scope) -> Decimal:
    if isinstance(node.value, bool) or not isinstance(node.value, int | float):
        raise refused("expression", "only numeric literals are allowed")
    if isinstance(node.value, int):
        return Decimal(node.value)
    return scope.arithmetic.create_decimal(ast.get_source_segment(scope.source, node) or "")


def variable(node: ast.Name, scope: Scope) -> Decimal:
    if node.id not in scope.variables:
        raise refused("expression", f"variable '{node.id}' is not defined")
    return scope.variables[node.id]


def function_result(node: ast.Call, scope: Scope, depth: int) -> Decimal:
    if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS or node.keywords:
        raise refused("expression", f"only {', '.join(FUNCTIONS)} may be called")
    arguments = [number_of(argument, scope, depth) for argument in node.args]
    return FUNCTIONS[node.func.id](scope.arithmetic, arguments)


def number_of(node: ast.expr, scope: Scope, depth: int) -> Decimal:
    if depth > MAX_DEPTH:
        raise refused("expression", f"must not nest deeper than {MAX_DEPTH} levels")
    if isinstance(node, ast.Constant):
        return literal(node, scope)
    if isinstance(node, ast.Name):
        return variable(node, scope)
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY_OPERATIONS:
        left = number_of(node.left, scope, depth + 1)
        right = number_of(node.right, scope, depth + 1)
        return BINARY_OPERATIONS[type(node.op)](scope.arithmetic, left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPERATIONS:
        operand = number_of(node.operand, scope, depth + 1)
        return UNARY_OPERATIONS[type(node.op)](scope.arithmetic, operand)
    if isinstance(node, ast.Call):
        return function_result(node, scope, depth + 1)
    raise refused("expression", f"{type(node).__name__} is not allowed in a calculation")


def parsed(expression: str) -> tuple[str, ast.expr]:
    if not isinstance(expression, str):
        raise refused("expression", "must be a string")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise refused("expression", f"must not exceed {MAX_EXPRESSION_LENGTH} characters")
    source = expression.strip()
    try:
        return source, ast.parse(source, mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise refused("expression", "is not a valid arithmetic expression") from error


def evaluate(expression: str, variables: Mapping[str, Number]) -> Decimal:
    arithmetic = Context(
        prec=PRECISION, rounding=ROUND_HALF_UP, traps=[InvalidOperation, DivisionByZero, Overflow]
    )
    source, body = parsed(expression)
    scope = Scope(source, exact_variables(variables, arithmetic), arithmetic)
    try:
        return number_of(body, scope, 1)
    except DivisionByZero as error:
        raise refused("expression", "divides by zero") from error
    except DecimalException as error:
        raise refused("expression", "cannot be computed as a finite decimal") from error
