from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, require_attempts
from motif.agent.blocks.structured_output.service import Parse, parsed_response
from motif.agent.sdk import Context, block


@block(role="structured_output", description="Typed model call")
async def structured_output[T](
    ctx: Context,
    model: ModelProvider,
    input: Any,
    parse: Parse[T],
    *,
    prompt: str | None = None,
    parameters: Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> T:
    require_attempts(attempts, "blocks/structured_output/block.py")
    request = ModelRequest(prompt or "", input, parameters or {})
    return await parsed_response(ctx, model, request, parse, attempts)
