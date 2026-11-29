from collections.abc import Callable, Mapping
from typing import Any

from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    read_within_attempts,
)
from motif.agent.sdk import Context, SdkError

type Parse[T] = Callable[[Mapping[str, Any]], T]
PARSE_REJECTIONS = (ValueError, TypeError, KeyError)


class StructuredOutputInvalid(SdkError): ...


async def parsed_response[T](
    ctx: Context, model: ModelProvider, request: ModelRequest, parse: Parse[T], attempts: int
) -> T:
    rejections = (*PARSE_REJECTIONS, ModelResponseInvalid)
    try:
        return await read_within_attempts(ctx, model, request, parse, rejections, attempts)
    except rejections as error:
        raise StructuredOutputInvalid(
            "blocks/structured_output/service.py: response: was rejected by the parser"
        ) from error
