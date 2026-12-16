from collections.abc import Mapping
from functools import partial
from typing import Any

from motif.agent.blocks.common import BlockInvalid
from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, read_within_attempts
from motif.agent.sdk import Context

MODULE = "blocks/generate/service.py"

TEXT_FIELD = "text"


class GenerationInvalid(BlockInvalid): ...


def generated_text(response: Mapping[str, Any], *, maximum_length: int | None) -> str:
    text = response.get(TEXT_FIELD)
    if not isinstance(text, str) or not text.strip():
        raise GenerationInvalid(f"{MODULE}: text: '{TEXT_FIELD}' must be a non-empty string")
    if maximum_length is not None and len(text) > maximum_length:
        raise GenerationInvalid(f"{MODULE}: text: is longer than {maximum_length} characters")
    return text


async def generate_text(
    ctx: Context,
    model: ModelProvider,
    request: ModelRequest,
    *,
    maximum_length: int | None,
    attempts: int,
) -> str:
    read = partial(generated_text, maximum_length=maximum_length)
    return await read_within_attempts(
        ctx, model, request, read, rejections=(GenerationInvalid,), attempts=attempts
    )
