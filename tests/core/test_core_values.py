from decimal import Decimal

import pytest

from motif.agent.core.values import json_object


def test_json_object_returns_the_object_form() -> None:
    assert json_object({"a": Decimal("1.5")}) == {"a": "1.5"}


def test_json_object_refuses_a_value_without_an_object_form() -> None:
    with pytest.raises(TypeError, match=r"core/values.py: value: list has no JSON object form"):
        json_object([1])
