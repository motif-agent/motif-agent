from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.common import (
    MAX_TEXT_CHARS,
    require_bounded_json,
    require_bounded_text,
)
from tystio.agent.blocks.generate.service import generate_text
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    require_attempts,
)
from tystio.agent.kernel.checks import require_count
from tystio.agent.sdk import Context, block

MODULE = "blocks/generate/block.py"


@block(role="generate", description="Generate text (answer, summary, rewrite)")
async def generate(
    ctx: Context,
    prompt: str,
    input: Any,
    *,
    model: ModelProvider,
    parameters: Mapping[str, Any] | None = None,
    maximum_length: int | None = None,
    attempts: int = 1,
) -> str:
    require_bounded_text(MODULE, "prompt", prompt)
    require_bounded_json(MODULE, "input", input)
    if maximum_length is not None:
        require_count(MODULE, "maximum_length", maximum_length, at_least=1)
        if maximum_length > MAX_TEXT_CHARS:
            raise ValueError(f"{MODULE}: maximum_length: must not exceed {MAX_TEXT_CHARS}")
    require_attempts(attempts, MODULE)
    text: dict[str, Any] = {"type": "string", "minLength": 1}
    if maximum_length is not None:
        text["maxLength"] = maximum_length
    request = ModelRequest(prompt, input, parameters or {}, object_schema({"text": text}, ["text"]))
    return await generate_text(
        ctx, model, request, maximum_length=maximum_length, attempts=attempts
    )
