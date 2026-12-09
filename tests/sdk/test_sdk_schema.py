from typing import Annotated

import pytest

from motif.agent.sdk.schema import parameters_schema, schema_of


def test_annotated_text_becomes_a_description() -> None:
    assert schema_of(Annotated[int, "how many"]) == {"type": "integer", "description": "how many"}
    assert schema_of(Annotated[int, 3]) == {"type": "integer"}


def test_an_unannotated_parameter_has_no_schema() -> None:
    with pytest.raises(TypeError, match=r"parameter 'value' has no annotation"):
        parameters_schema(lambda value: value)
