from collections.abc import Sequence

from motif.agent.blocks.common import comparable, compiled_pattern
from motif.agent.blocks.extract.service import (
    Entity,
    EntityType,
    Extraction,
    Patterns,
    distinct_in_reading_order,
    extract_by_model,
    extract_by_patterns,
)
from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.sdk import Context, block


def types_of(types: Sequence[EntityType | str]) -> tuple[EntityType, ...]:
    if isinstance(types, str):
        raise ValueError("blocks/extract/block.py: types: must be a sequence, not one string")
    return tuple(EntityType(name) if isinstance(name, str) else name for name in types)


def require_compilable(patterns: Patterns) -> None:
    for name, expressions in patterns.items():
        for expression in expressions:
            compiled_pattern(
                expression,
                f"blocks/extract/block.py: patterns: type '{name}' has an invalid pattern",
            )


def require_consistent_arguments(
    types: Sequence[EntityType],
    patterns: Patterns | None,
    model: ModelProvider | None,
    prompt: str | None,
    attempts: int,
) -> None:
    names = [entity_type.name for entity_type in types]
    if not names:
        raise ValueError("blocks/extract/block.py: types: must not be empty")
    if len({comparable(name) for name in names}) != len(names):
        raise ValueError("blocks/extract/block.py: types: names must be unique")
    if patterns is not None and not set(patterns) <= set(names):
        raise ValueError("blocks/extract/block.py: patterns: name a type that is not a candidate")
    if patterns is not None:
        require_compilable(patterns)
    if prompt is not None and model is None:
        raise ValueError("blocks/extract/block.py: prompt: is only used with a model")
    if patterns is None and model is None:
        raise ValueError("blocks/extract/block.py: method: give patterns, a model, or both")
    require_attempts(attempts, "blocks/extract/block.py")


@block(role="extract", description="Extract entities and slots (with positions)")
async def extract(
    ctx: Context,
    text: str,
    types: Sequence[EntityType | str],
    *,
    patterns: Patterns | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
) -> Extraction:
    types = types_of(types)
    require_consistent_arguments(types, patterns, model, prompt, attempts)
    found: tuple[Entity, ...] = ()
    if patterns is not None:
        found += extract_by_patterns(text, types, patterns)
    if model is not None:
        found += await extract_by_model(ctx, model, text, types, prompt or "", attempts=attempts)
    return Extraction(distinct_in_reading_order(found))
