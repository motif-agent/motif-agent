from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any

import pytest

from tystio.agent.sdk.schema import parameters_schema, parser_of, schema_of


def test_annotated_text_becomes_a_description() -> None:
    assert schema_of(Annotated[int, "how many"]) == {"type": "integer", "description": "how many"}
    assert schema_of(Annotated[int, 3]) == {"type": "integer"}


def test_an_unannotated_parameter_has_no_schema() -> None:
    with pytest.raises(TypeError, match=r"parameter 'value' has no annotation"):
        parameters_schema(lambda value: value)


async def common_tool(
    options: dict[str, Any], key: int | str, anything: Any, items: list[Any], amount: Decimal
) -> str:
    return ""


def test_common_tool_parameter_types_have_a_schema() -> None:
    properties = parameters_schema(common_tool)["properties"]
    assert properties == {
        "options": {"type": "object", "additionalProperties": {}},
        "key": {"anyOf": [{"type": "integer"}, {"type": "string"}]},
        "anything": {},
        "items": {"type": "array", "items": {}},
        "amount": {"type": "string"},
    }
    assert schema_of(list) == {"type": "array", "items": {}}
    assert schema_of(dict) == {"type": "object", "additionalProperties": {}}


@dataclass(frozen=True)
class Choice:
    key: int | str | None


def test_a_union_reads_the_first_type_that_fits() -> None:
    parse = parser_of(Choice)
    assert parse({"key": 3}) == Choice(3)
    assert parse({"key": "a"}) == Choice("a")
    assert parse({"key": None}) == Choice(None)
    with pytest.raises(ValueError, match=r"response\.key: matches none of the allowed types"):
        parse({"key": 1.5})
    assert schema_of(Decimal) == {"type": ["string", "number"]}
