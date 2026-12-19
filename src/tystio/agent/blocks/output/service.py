from collections.abc import Callable, Mapping
from typing import Any

from tystio.agent.blocks.common import BlockInvalid
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    read_within_attempts,
)
from tystio.agent.sdk import Context
from tystio.agent.sdk.schema import is_dataclass_type, parser_of, schema_of

MODULE = "blocks/output/service.py"

type Parse[T] = Callable[[Mapping[str, Any]], T]
PARSE_REJECTIONS = (ValueError, TypeError, KeyError)
STRUCTURED_PROMPT = "Produce the requested output for the input as one JSON object."


class StructuredOutputInvalid(BlockInvalid): ...


def parse_and_schema[T](
    parse: Parse[T] | type[T], response_schema: Mapping[str, Any] | None
) -> tuple[Parse[T], Mapping[str, Any] | None]:
    if is_dataclass_type(parse):
        return parser_of(parse), response_schema or schema_of(parse)
    if not callable(parse):
        raise ValueError(f"{MODULE}: parse: must be a dataclass or a function")
    return parse, response_schema


def rejecting_parse[T](parse: Parse[T]) -> Parse[T]:
    def read(response: Mapping[str, Any]) -> T:
        try:
            return parse(response)
        except PARSE_REJECTIONS as error:
            raise StructuredOutputInvalid(
                f"{MODULE}: response: was rejected by the parser: {error}"
            ) from error

    return read


async def parsed_response[T](
    ctx: Context, model: ModelProvider, request: ModelRequest, parse: Parse[T], *, attempts: int
) -> T:
    """Only the parse step is guarded; an error from the model call itself propagates."""
    read = rejecting_parse(parse)
    try:
        return await read_within_attempts(
            ctx, model, request, read, rejections=(StructuredOutputInvalid,), attempts=attempts
        )
    except ModelResponseInvalid as error:
        raise StructuredOutputInvalid(
            f"{MODULE}: response: was rejected by the parser: {error}"
        ) from error
