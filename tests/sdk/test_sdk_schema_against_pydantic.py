"""The schema converter agrees with Pydantic strict JSON mode, apart from the listed choices."""

import dataclasses
import json
import operator
import types
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from tystio.agent.sdk import schema

pydantic = pytest.importorskip("pydantic")

CORPUS = settings(
    max_examples=1500,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)
SCALARS = st.sampled_from([bool, int, float, str, date, Decimal, Literal["a", "b", 1]])
NESTED = st.recursive(
    SCALARS,
    lambda inner: st.one_of(
        inner.map(lambda item: types.GenericAlias(list, (item,))),
        inner.map(lambda item: types.GenericAlias(dict, (str, item))),
        inner.map(lambda item: operator.or_(item, types.NoneType)),
        inner.map(lambda item: types.GenericAlias(tuple, (item, ...))),
    ),
    max_leaves=4,
)
SAMPLES = ["2026-01-02", "2026-02-30", "1.5", "1e3", " 7", "NaN", "1_000", "a", "b", ""]
JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.sampled_from(SAMPLES)
    | st.text(max_size=5),
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=3), inner, max_size=3)
    ),
    max_leaves=6,
)


def converted(annotation: Any, value: Any) -> tuple[bool, Any]:
    try:
        return True, schema.compiled(annotation, frozenset())[1](value, "value")
    except ValueError:
        return False, None


def by_pydantic(annotation: Any, value: Any) -> tuple[bool, Any]:
    adapter = pydantic.TypeAdapter(annotation)
    try:
        return True, adapter.validate_json(json.dumps(value), strict=True)
    except pydantic.ValidationError:
        return False, None


def holds_a_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, dict):
        return any(holds_a_bool(item) for item in value.values())
    if isinstance(value, list):
        return any(holds_a_bool(item) for item in value)
    return False


@CORPUS
@given(NESTED, JSON)
def test_a_value_is_accepted_and_converted_as_pydantic_strict_json_mode_does(
    annotation: Any, value: Any
) -> None:
    # Why: Pydantic matches true to Literal 1; the choice test below covers that difference.
    assume(not ("Literal" in repr(annotation) and holds_a_bool(value)))
    assert converted(annotation, value) == by_pydantic(annotation, value)


def test_a_literal_refuses_true_for_1_where_pydantic_takes_it() -> None:
    assert converted(Literal["a", 1], True) == (False, None)
    assert by_pydantic(Literal["a", 1], True) == (True, 1)


def test_a_union_takes_the_first_member_that_fits_where_pydantic_takes_the_exact_type() -> None:
    assert type(converted(Decimal | int, 7)[1]) is Decimal
    assert type(by_pydantic(Decimal | int, 7)[1]) is int
    assert type(converted(int | Decimal, 7)[1]) is int


@dataclasses.dataclass(frozen=True)
class Point:
    x: int
    label: str = ""


def test_a_record_refuses_unknown_fields_where_pydantic_ignores_them() -> None:
    assert by_pydantic(Point, {"x": 1, "extra": True}) == (True, Point(1))
    assert converted(Point, {"x": 1, "extra": True}) == (False, None)
    assert converted(Point, {"x": 1}) == by_pydantic(Point, {"x": 1})


@pytest.mark.parametrize("annotation", [set[int], datetime, bytes, tuple[int, str]])
def test_types_without_one_json_shape_are_refused_where_pydantic_accepts_them(
    annotation: Any,
) -> None:
    pydantic.TypeAdapter(annotation).json_schema()
    with pytest.raises(TypeError):
        schema.schema_of(annotation)


def test_a_tool_asks_for_a_decimal_as_text_where_pydantic_offers_a_number_or_text() -> None:
    def pay(amount: Decimal) -> None: ...

    assert schema.parameters_schema(pay)["properties"]["amount"] == {"type": "string"}
    assert schema.schema_of(Decimal) == {"type": ["string", "number"]}
    offered = pydantic.TypeAdapter(Decimal).json_schema()["anyOf"]
    assert {part["type"] for part in offered} == {"number", "string"}


def choices(schema_part: dict[str, Any]) -> list[Any]:
    if "anyOf" in schema_part:
        return [choice for part in schema_part["anyOf"] for choice in choices(canonical(part))]
    if isinstance(schema_part.get("type"), list):
        rest = {key: value for key, value in schema_part.items() if key != "type"}
        return [{**rest, "type": kind} for kind in schema_part["type"]]
    return [schema_part]


def canonical(schema_part: Any) -> Any:
    """One spelling of a schema: unions flattened and sorted, a list of types as a union."""
    if isinstance(schema_part, list):
        return [canonical(value) for value in schema_part]
    if not isinstance(schema_part, dict):
        return schema_part
    spelled = {key: canonical(value) for key, value in schema_part.items()}
    options = sorted(choices(spelled), key=lambda part: json.dumps(part, sort_keys=True))
    return options[0] if len(options) == 1 else {"anyOf": options}


@CORPUS
@given(NESTED)
def test_a_schema_says_what_the_pydantic_schema_says(annotation: Any) -> None:
    expected = canonical(pydantic.TypeAdapter(annotation).json_schema())
    assert canonical(schema.schema_of(annotation)) == expected
