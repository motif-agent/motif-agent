from dataclasses import dataclass
from decimal import Decimal

import pytest

from motif.agent.core.values import json_object, json_value


def test_json_object_returns_the_object_form() -> None:
    assert json_object({"a": Decimal("1.5")}) == {"a": "1.5"}


def test_json_object_refuses_a_value_without_an_object_form() -> None:
    with pytest.raises(TypeError, match=r"core/values.py: value: list has no JSON object form"):
        json_object([1])


def test_a_refused_dataclass_field_is_named_by_its_path() -> None:
    @dataclass(frozen=True)
    class Inner:
        raw: object

    @dataclass(frozen=True)
    class Outer:
        inner: Inner

    with pytest.raises(
        TypeError, match=r"^core/values.py: value\.inner\.raw: bytes has no JSON form$"
    ):
        json_value(Outer(Inner(b"x")))
    with pytest.raises(
        TypeError, match=r"^core/values.py: value: a set must hold mutually comparable items$"
    ):
        json_value({1, "a"})


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("0E-8"), "0.00000000"),
        (Decimal("2.7E-7"), "0.00000027"),
        (Decimal("1E+3"), "1000"),
        (Decimal("-1.50"), "-1.50"),
        (Decimal("NaN"), "NaN"),
        (Decimal("1E+5000"), "1E+5000"),
    ],
)
def test_decimals_are_written_in_fixed_point_unless_the_exponent_is_huge(
    value: Decimal, text: str
) -> None:
    assert json_value(value) == text
