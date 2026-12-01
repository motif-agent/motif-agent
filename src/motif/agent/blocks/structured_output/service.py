from collections.abc import Callable, Mapping
from typing import Any

from motif.agent.blocks.common import BlockInvalid
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    read_within_attempts,
)
from motif.agent.blocks.structured_output.typed import is_dataclass_type, parser_of, schema_of
from motif.agent.sdk import Context

type Parse[T] = Callable[[Mapping[str, Any]], T]
PARSE_REJECTIONS = (ValueError, TypeError, KeyError)
STRUCTURED_PROMPT = "Produce the requested output for the input as one JSON object."


class StructuredOutputInvalid(BlockInvalid): ...


def parse_and_schema[T](
    parse: Parse[T] | type[T], response_schema: Mapping[str, Any] | None
) -> tuple[Parse[T], Mapping[str, Any] | None]:
    if is_dataclass_type(parse):
        cls: type[T] = parse  # type: ignore[assignment]
        return parser_of(cls), response_schema or schema_of(cls)
    if not callable(parse):
        raise ValueError(
            "blocks/structured_output/service.py: parse: must be a dataclass or a function"
        )
    return parse, response_schema


async def parsed_response[T](
    ctx: Context, model: ModelProvider, request: ModelRequest, parse: Parse[T], attempts: int
) -> T:
    rejections = (*PARSE_REJECTIONS, ModelResponseInvalid)
    try:
        return await read_within_attempts(ctx, model, request, parse, rejections, attempts)
    except rejections as error:
        raise StructuredOutputInvalid(
            f"blocks/structured_output/service.py: response: was rejected by the parser: {error}"
        ) from error
