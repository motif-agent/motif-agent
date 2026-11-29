from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.generate.service import generate_text
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, require_attempts
from motif.agent.sdk import Context, block


@block(role="generate", description="Generate text (answer, summary, rewrite)")
async def generate(
    ctx: Context,
    model: ModelProvider,
    prompt: str,
    input: Any,
    *,
    parameters: Mapping[str, Any] | None = None,
    maximum_length: int | None = None,
    attempts: int = 1,
) -> str:
    if maximum_length is not None and maximum_length < 1:
        raise ValueError("blocks/generate/block.py: maximum_length: must be at least 1")
    require_attempts(attempts, "blocks/generate/block.py")
    request = ModelRequest(prompt, input, parameters or {})
    return await generate_text(
        ctx, model, request, maximum_length=maximum_length, attempts=attempts
    )
