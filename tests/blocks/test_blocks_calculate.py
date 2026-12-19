from decimal import Decimal
from typing import Any

import pytest

from block_fakes import EventLog, codes, running, verified
from tystio.agent.blocks.calculate import (
    CalculationInvalid,
    CalculationVerifier,
    calculate,
    evaluate,
)
from tystio.agent.blocks.calculate.service import MAX_DEPTH, MAX_EXPRESSION_LENGTH
from tystio.agent.sdk import AuditEventType, Verdict


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("1 + 2 * 3", "7"),
        ("(1 + 2) * 3", "9"),
        ("10 - 4 - 3", "3"),
        ("7 / 2", "3.5"),
        ("0.1 + 0.2", "0.3"),
        ("-3 + +5", "2"),
        ("--4", "4"),
        ("1 / 3", "0.3333333333333333333333333333"),
        ("2.50 * 2", "5.00"),
        ("round(2.5)", "3"),
        ("round(-2.5)", "-3"),
        ("round(1.005, 2)", "1.01"),
        ("round(1234, -2)", "1.2E+3"),
        ("abs(-1.5)", "1.5"),
        ("min(3, 1, 2)", "1"),
        ("max(3, 1, 2)", "3"),
        ("max(min(5, 9), abs(-7))", "7"),
        ("  12  ", "12"),
        ("1_000 + 0", "1000"),
        ("2 ** 10", "1024"),
        ("-2 ** 2", "-4"),
        ("2 ** -2", "0.25"),
        ("1000 * (1 + 0.05) ** 3", "1157.625000"),
        ("4 ** 0.5", "2.000000000000000000000000000"),
        ("floor(2.7)", "2"),
        ("floor(-2.1)", "-3"),
        ("ceil(2.1)", "3"),
        ("ceil(-2.7)", "-2"),
        ("trunc(-2.7)", "-2"),
        ("trunc(12345.678, 1)", "12345.6"),
        ("trunc(12345, -3)", "1.2E+4"),
        ("floor(1.239, 2)", "1.23"),
        ("ceil(1.231, 2)", "1.24"),
    ],
)
def test_evaluate_computes_exact_decimals(expression: str, expected: str) -> None:
    result = evaluate(expression, {})
    assert isinstance(result, Decimal)
    assert result == Decimal(expected)
    assert str(result) == expected


@pytest.mark.parametrize(
    ("expression", "variables", "expected"),
    [
        ("0*-1", {}, "0"),
        ("-0", {}, "0"),
        ("round(-0.4)", {}, "0"),
        ("trunc(-0.5)", {}, "0"),
        ("ceil(-0.04, 1)", {}, "0.0"),
        ("-0.00 * 3", {}, "0.00"),
        ("zero", {"zero": "-0"}, "0"),
        ("zero / 7", {"zero": Decimal("-0.0")}, "0.0"),
    ],
)
def test_evaluate_never_returns_negative_zero(
    expression: str, variables: dict[str, Decimal | int | str], expected: str
) -> None:
    result = evaluate(expression, variables)
    assert str(result) == expected
    assert not result.is_signed()


def test_evaluate_reads_variables_as_exact_numbers() -> None:
    variables: dict[str, Decimal | int | str] = {
        "price": "19.99",
        "qty": 3,
        "rate": Decimal("0.1"),
    }
    assert evaluate("price * qty * (1 - rate)", variables) == Decimal("53.9730")


@pytest.mark.parametrize(
    ("expression", "reason"),
    [
        ("1 / 0", "divides by zero"),
        ("1 / (2 - 2)", "divides by zero"),
        ("x.real", "Attribute is not allowed"),
        ("(-8) ** 0.5", "cannot be computed as a finite decimal"),
        ("0 ** -1", "divides by zero"),
        ("10 ** 1000000", "cannot be computed as a finite decimal"),
        ("7 // 2", "BinOp is not allowed"),
        ("7 % 2", "BinOp is not allowed"),
        ("~1", "UnaryOp is not allowed"),
        ("not 1", "UnaryOp is not allowed"),
        ("1 < 2", "Compare is not allowed"),
        ("[1, 2]", "List is not allowed"),
        ("x[0]", "Subscript is not allowed"),
        ("(lambda: 1)()", "only round, floor, ceil, trunc, abs, min, max may be called"),
        ("pow(2, 3)", "only round, floor, ceil, trunc, abs, min, max may be called"),
        ("__import__('os')", "only round, floor, ceil, trunc, abs, min, max may be called"),
        ("x.__class__()", "only round, floor, ceil, trunc, abs, min, max may be called"),
        ("round(1.5, ndigits=0)", "only round, floor, ceil, trunc, abs, min, max may be called"),
        ("'1' + '2'", "only numeric literals"),
        ("True + 1", "only numeric literals"),
        ("1j", "only numeric literals"),
        ("None", "only numeric literals"),
        ("y + 1", "variable 'y' is not defined"),
        ("round()", "round takes a number"),
        ("round(1, 2, 3)", "round takes a number"),
        ("abs(1, 2)", "abs takes exactly one number"),
        ("min()", "min takes at least one number"),
        ("max()", "max takes at least one number"),
        ("1 +", "is not a valid arithmetic expression"),
        ("x = 1", "is not a valid arithmetic expression"),
        ("", "is not a valid arithmetic expression"),
        ("1e999999999999", "cannot be computed as a finite decimal"),
        ("round(1, 0.5)", "round takes a whole number of places"),
        ("floor(1, 2, 3)", "floor takes a number and an optional number of places"),
        ("9" * 30 + " * " + "9" * 30 + " * 1e999999990", "cannot be computed"),
    ],
)
def test_evaluate_refuses_anything_but_plain_arithmetic(expression: str, reason: str) -> None:
    with pytest.raises(CalculationInvalid, match="blocks/calculate/service.py: ") as raised:
        evaluate(expression, {"x": 1})
    assert reason in str(raised.value)


def test_evaluate_refuses_overlong_and_deeply_nested_expressions() -> None:
    with pytest.raises(CalculationInvalid, match="must not exceed"):
        evaluate("1+" * MAX_EXPRESSION_LENGTH + "1", {})
    with pytest.raises(CalculationInvalid, match="must not nest deeper"):
        evaluate("-" * (MAX_DEPTH + 1) + "1", {})
    assert evaluate("-" * (MAX_DEPTH - 2) + "1", {}) == 1


@pytest.mark.parametrize(
    ("expression", "variables"),
    [
        ("10000000000000000000000000000 + 1", {}),
        ("9999999999999999999999999999 * 11", {}),
        ("x + 1", {"x": "10000000000000000000000000000"}),
        ("-x * 3", {"x": Decimal("0.12345678901234567890123456789")}),
        ("0.12345678901234567890123456789 - 1", {}),
        ("x + 1 / 1", {"x": "1234567890123456789012345678901"}),
        ("x * (2 / 2)", {"x": "1234567890123456789012345678901"}),
        ("x + 0 ** 1", {"x": "1234567890123456789012345678901"}),
        ("(x + 1) / 1", {"x": "1234567890123456789012345678901"}),
        ("-x + 0", {"x": "1234567890123456789012345678901"}),
    ],
)
def test_evaluate_refuses_sums_and_products_it_would_have_to_round(
    expression: str, variables: dict[str, Decimal | int | str]
) -> None:
    with pytest.raises(CalculationInvalid, match="cannot be computed exactly within 28"):
        evaluate(expression, variables)


def test_evaluate_rounds_only_where_it_divides_or_raises() -> None:
    wide = "10000000000000000000000000000.5"
    assert str(evaluate("x", {"x": wide})) == wide
    assert str(evaluate("abs(x)", {"x": "-" + wide})) == wide
    assert (
        str(evaluate("9999999999999999999999999999 * 10", {}))
        == "9.999999999999999999999999999E+28"
    )
    assert str(evaluate("1 / 3 + 1000", {})) == "1000.333333333333333333333333"
    assert str(evaluate("x / 4", {"x": wide})) == "2500000000000000000000000000"


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("-x", "-1234567890123456789012345678901"),
        ("--x", "1234567890123456789012345678901"),
        ("+x", "1234567890123456789012345678901"),
        ("-(-x)", "1234567890123456789012345678901"),
        ("abs(-x)", "1234567890123456789012345678901"),
    ],
)
def test_evaluate_negates_a_wide_number_exactly(expression: str, expected: str) -> None:
    assert str(evaluate(expression, {"x": "1234567890123456789012345678901"})) == expected


def test_evaluate_rounds_a_sum_only_when_an_operand_was_already_rounded() -> None:
    wide = {"x": "1234567890123456789012345678901"}
    assert str(evaluate("x / 1", wide)) == "1.234567890123456789012345679E+30"
    assert str(evaluate("x + 1 / 3", wide)) == "1.234567890123456789012345679E+30"
    assert str(evaluate("-(1 / 3) * 3", {})) == "-0.9999999999999999999999999999"


def test_evaluate_refuses_a_non_string_expression() -> None:
    with pytest.raises(CalculationInvalid, match="must be a string"):
        evaluate(12, {})  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [1.5, True, None, "abc", "NaN", "Infinity", Decimal("inf"), [1]])
def test_evaluate_refuses_inexact_or_non_numeric_variables(value: Any) -> None:
    with pytest.raises(CalculationInvalid, match="'x' must be a finite Decimal"):
        evaluate("x + 1", {"x": value})


async def test_calculate_block_runs_through_the_development_runtime() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        assert await calculate(ctx, "a * b + 1", variables={"a": 2, "b": "0.5"}) == Decimal("2.0")
        assert await calculate(ctx, "max(1, 2)") == 2
        with pytest.raises(CalculationInvalid, match="divides by zero"):
            await calculate(ctx, "1 / 0")
    assert [event.attributes.get("role") for event in log.of(AuditEventType.BLOCK_COMPLETED)] == [
        "calculate",
        "calculate",
    ]
    assert len(log.of(AuditEventType.BLOCK_FAILED)) == 1


def claim(expression: Any, result: Any, variables: Any = None) -> dict[str, Any]:
    described: dict[str, Any] = {"expression": expression, "result": result}
    if variables is not None:
        described["variables"] = variables
    return described


@pytest.mark.parametrize(
    "subject",
    [
        {"calculation": claim("1 + 1", "2")},
        {"calculation": claim("1 + 1", 2)},
        {"calculation": claim("1 + 1", "2.0")},
        {"calculation": claim("a * 2", "5", {"a": "2.5"})},
        {"calculation": [claim("1 + 1", "2"), claim("3 * 3", 9)]},
    ],
)
async def test_calculation_verifier_passes_a_recomputed_result(subject: Any) -> None:
    result = await verified(CalculationVerifier("blocks.calc"), subject)
    assert result.verdict is Verdict.PASS
    assert result.diagnostics == ()


@pytest.mark.parametrize(
    ("subject", "code"),
    [
        ({"calculation": claim("1 + 1", "3")}, "result_mismatch"),
        ({"calculation": [claim("1 + 1", "2"), claim("2 + 2", "5")]}, "result_mismatch"),
        ({"calculation": claim("1 / 0", "0")}, "calculation_invalid"),
        ({"calculation": claim("7 % 2", "1")}, "calculation_invalid"),
        ({"calculation": claim("2 ** 2", "5")}, "result_mismatch"),
        ({"calculation": claim("1 / 3", "0." + "3" * 28 + "4")}, "result_mismatch"),
        (
            {"calculation": claim("10000000000000000000000000000 + 1", "1" + "0" * 28)},
            "calculation_invalid",
        ),
        ({"calculation": claim("1 + 1", 2.0)}, "calculation_invalid"),
        ({"calculation": claim("1 + 1", None)}, "calculation_invalid"),
        ({"calculation": claim("a", "1", ["a"])}, "calculation_invalid"),
        ({"calculation": claim("a", "1", {"a": 1.0})}, "calculation_invalid"),
        ({"calculation": claim(None, "1")}, "calculation_invalid"),
        ({"calculation": "1 + 1 = 2"}, "calculation_invalid"),
        ({"calculation": []}, "calculation_invalid"),
        ({"other": claim("1 + 1", "2")}, "calculation_invalid"),
        ({"calculation": [claim("1 + 1", "3"), claim("1 / 0", "1")]}, "calculation_invalid"),
    ],
)
async def test_calculation_verifier_fails_wrong_or_unreadable_claims(
    subject: Any, code: str
) -> None:
    result = await verified(CalculationVerifier("blocks.calc"), subject)
    assert result.verdict is Verdict.FAIL
    assert codes(result) == (code,)
    assert result.diagnostics[0].target == "calculation"


async def test_calculation_verifier_reads_a_nested_field() -> None:
    verifier = CalculationVerifier("blocks.calc", field="answer.math", verifier_id="calc-v")
    assert verifier.verifier_id == "calc-v"
    assert verifier.dimension_id == "blocks.calc"
    passing = {"answer": {"math": claim("6 / 4", "1.5")}}
    assert (await verified(verifier, passing)).verdict is Verdict.PASS
    failing = await verified(verifier, {"answer": {"math": claim("6 / 4", "1.4")}})
    assert failing.diagnostics[0].target == "answer.math"
