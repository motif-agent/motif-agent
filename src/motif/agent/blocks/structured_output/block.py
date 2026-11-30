from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, require_attempts
from motif.agent.blocks.structured_output.service import (
    STRUCTURED_PROMPT,
    Parse,
    parse_and_schema,
    parsed_response,
)
from motif.agent.sdk import Context, block


@block(role="structured_output", description="Typed model call")
async def structured_output[T](
    ctx: Context,
    model: ModelProvider,
    input: Any,
    parse: Parse[T] | type[T],
    *,
    prompt: str | None = None,
    parameters: Mapping[str, Any] | None = None,
    attempts: int = 1,
    response_schema: Mapping[str, Any] | None = None,
) -> T:
    require_attempts(attempts, "blocks/structured_output/block.py")
    parser, schema = parse_and_schema(parse, response_schema)
    request = ModelRequest(prompt or STRUCTURED_PROMPT, input, parameters or {}, schema)
    return await parsed_response(ctx, model, request, parser, attempts)
