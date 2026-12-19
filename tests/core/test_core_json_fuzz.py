import json
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from hypothesis_support import examples
from tystio.agent.kernel.digest import (
    MAX_JSON_DEPTH,
    JsonRefused,
    UnverifiableValue,
    canonical_json,
    exact_json,
    strict_json,
)
from tystio.agent.kernel.values import json_value

JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=8),
    lambda inner: (
        st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=4), inner, max_size=4)
    ),
    max_leaves=12,
)
JSON_PIECES = st.sampled_from(
    [
        "{",
        "}",
        "[",
        "]",
        ",",
        ":",
        '"a"',
        '"\\u00e9"',
        '"\\',
        "1",
        "-0",
        "1e999",
        "1.5",
        "0.1",
        "12345678901234567890.5",
        "NaN",
        "Infinity",
        "true",
        "null",
        " ",
        '"',
        "\\ud800",
    ]
)
NEAR_JSON = st.lists(JSON_PIECES, max_size=30).map("".join)


def edited(text: str, data: st.DataObject) -> str:
    """The text with one character replaced, inserted or removed."""
    if not text:
        return text
    at = data.draw(st.integers(min_value=0, max_value=len(text) - 1), label="at")
    piece = data.draw(st.sampled_from(["", "{", "]", '"', ",", "1", "\\", "\x00"]), label="piece")
    return text[:at] + piece + text[at + data.draw(st.integers(0, 1), label="drop") :]


@examples(300)
@given(st.one_of(st.binary(max_size=64), st.text(max_size=64), NEAR_JSON))
def test_strict_json_reads_any_input_or_refuses_it_with_a_value_error(content: Any) -> None:
    try:
        strict_json(content)
    except ValueError:
        pass


@examples(300)
@given(st.one_of(st.binary(max_size=64), st.text(max_size=64), NEAR_JSON))
def test_exact_json_refuses_every_bad_input_with_unverifiable_value(content: Any) -> None:
    try:
        exact_json(content)
    except UnverifiableValue:
        pass


@examples(200)
@given(JSON, st.data())
def test_an_edited_canonical_document_reads_back_or_is_refused(value: Any, data: Any) -> None:
    text = edited(canonical_json(value), data)
    try:
        read = strict_json(text)
    except ValueError:
        return
    assert strict_json(canonical_json(read)) == read


@examples(100)
@given(JSON)
def test_exact_json_keeps_every_float_it_accepts_exactly(value: Any) -> None:
    text = canonical_json(value)
    assert exact_json(text) == strict_json(text) == value


@examples(100)
@given(st.dictionaries(st.text(max_size=3), JSON, min_size=1, max_size=3), st.data())
def test_a_repeated_key_is_refused_however_it_is_spelled(value: dict[str, Any], data: Any) -> None:
    key = data.draw(st.sampled_from(sorted(value)), label="key")
    spelled = json.dumps(key, ensure_ascii=True)
    text = canonical_json(value)[:-1] + f",{spelled}:null}}"
    with pytest.raises(JsonRefused, match="appears twice"):
        strict_json(text)


@examples(30)
@given(st.integers(min_value=MAX_JSON_DEPTH + 1, max_value=50_000), st.sampled_from("[{"))
def test_nesting_past_the_limit_is_refused_quickly(depth: int, opener: str) -> None:
    text = (opener + ('"k":' if opener == "{" else "")) * depth
    with pytest.raises(JsonRefused, match="nested"):
        strict_json(text)


VALUES = st.recursive(
    st.none()
    | st.integers()
    | st.text(max_size=4)
    | st.decimals()
    | st.dates()
    | st.binary(max_size=2),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.tuples(inner)
        | st.dictionaries(st.text(max_size=2) | st.integers(), inner, max_size=3)
        | st.sets(st.integers(), max_size=2)
    ),
    max_leaves=10,
)


@examples(200)
@given(VALUES)
def test_json_value_converts_or_refuses_with_a_type_error(value: Any) -> None:
    try:
        converted = json_value(value)
    except TypeError as refusal:
        assert str(refusal).startswith("kernel/values.py: value")
        return
    assert json_value(converted) == converted


@examples(200)
@given(st.decimals(allow_nan=False, allow_infinity=False))
def test_a_decimal_becomes_text_that_reads_back_as_the_same_number(amount: Decimal) -> None:
    assert Decimal(json_value(amount)) == amount
