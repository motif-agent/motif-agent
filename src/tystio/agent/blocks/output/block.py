from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.output.service import (
    STRUCTURED_PROMPT,
    Parse,
    parse_and_schema,
    parsed_response,
)
from tystio.agent.blocks.repository.model import ModelProvider, ModelRequest, require_attempts
from tystio.agent.sdk import Context, block

MODULE = "blocks/output/block.py"


@block(role="output.generate", description="Typed model call")
async def generate[T](
    ctx: Context,
    input: Any,
    parse: Parse[T] | type[T],
    *,
    model: ModelProvider,
    prompt: str | None = None,
    parameters: Mapping[str, Any] | None = None,
    attempts: int = 1,
    response_schema: Mapping[str, Any] | None = None,
) -> T:
    require_attempts(attempts, MODULE)
    parser, schema = parse_and_schema(parse, response_schema)
    request = ModelRequest(prompt or STRUCTURED_PROMPT, input, parameters or {}, schema)
    return await parsed_response(ctx, model, request, parser, attempts=attempts)
