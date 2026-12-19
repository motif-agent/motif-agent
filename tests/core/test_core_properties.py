from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from tystio.agent.kernel.digest import canonical_json, strict_json
from tystio.agent.kernel.values import json_value

REPRODUCIBLE = settings(derandomize=True, database=None, deadline=None)

JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(), inner, max_size=4),
    max_leaves=20,
)


class Color(StrEnum):
    RED = "red"
    BLUE = "blue"


VALUES = st.recursive(
    JSON | st.decimals(allow_nan=False, allow_infinity=False) | st.dates() | st.sampled_from(Color),
    lambda inner: (
        st.lists(inner, max_size=4)
        | st.tuples(inner, inner)
        | st.dictionaries(st.text(), inner, max_size=4)
    ),
    max_leaves=20,
)


@REPRODUCIBLE
@given(JSON)
def test_canonical_json_reads_back_as_the_same_value(value: Any) -> None:
    assert strict_json(canonical_json(value)) == value


@REPRODUCIBLE
@given(st.dictionaries(st.text(), JSON, max_size=6))
def test_canonical_json_ignores_key_order(value: dict[str, Any]) -> None:
    reversed_order = dict(reversed(list(value.items())))
    assert canonical_json(reversed_order) == canonical_json(value)


@REPRODUCIBLE
@given(VALUES)
def test_json_value_is_plain_json_and_stable(value: Any) -> None:
    once = json_value(value)
    assert json_value(once) == once
    assert strict_json(canonical_json(once)) == once


@REPRODUCIBLE
@given(st.decimals(allow_nan=False, allow_infinity=False), st.dates())
def test_decimals_and_dates_keep_their_exact_value(amount: Decimal, day: date) -> None:
    converted = json_value({"amount": amount, "day": day})
    assert converted["day"] == day.isoformat()
    read = Decimal(converted["amount"])
    assert read == amount
    exponent = amount.as_tuple().exponent
    assert isinstance(exponent, int)
    assert "E" not in converted["amount"] or abs(exponent) > 1000
    if exponent <= 0:
        assert read.as_tuple() == amount.as_tuple()
