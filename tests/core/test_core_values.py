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
