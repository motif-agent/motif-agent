from collections.abc import Sequence

from tystio.agent.blocks.common import PatternTable, require_bounded_text, require_pattern_table
from tystio.agent.blocks.extract.service import (
    Entity,
    EntityType,
    Extraction,
    distinct_in_reading_order,
    extract_by_model,
    extract_by_patterns,
    has_unique_names,
)
from tystio.agent.blocks.extract.service import library as library_setting
from tystio.agent.blocks.repository.model import ModelProvider, require_attempts
from tystio.agent.sdk import Context, block

MODULE = "blocks/extract/block.py"


def types_of(types: Sequence[EntityType | str]) -> tuple[EntityType, ...]:
    if isinstance(types, str):
        raise ValueError(f"{MODULE}: types: must be a sequence, not one string")
    return tuple(EntityType(name) if isinstance(name, str) else name for name in types)


def declared_patterns(
    types: Sequence[EntityType], patterns: PatternTable | None, library: PatternTable | None
) -> PatternTable | None:
    if patterns is not None and not set(patterns) <= {entity_type.name for entity_type in types}:
        raise ValueError(f"{MODULE}: patterns: name a type that is not a candidate")
    merged = {
        entity_type.name: (
            *entity_type.patterns,
            *(patterns or {}).get(entity_type.name, ()),
            *(library or {}).get(entity_type.name, ()),
        )
        for entity_type in types
    }
    found = {name: expressions for name, expressions in merged.items() if expressions}
    return found if found or patterns is not None else None


def require_consistent_arguments(
    types: Sequence[EntityType],
    patterns: PatternTable | None,
    model: ModelProvider | None,
    prompt: str | None,
    *,
    attempts: int,
) -> None:
    if not types:
        raise ValueError(f"{MODULE}: types: must not be empty")
    if not has_unique_names(types):
        raise ValueError(f"{MODULE}: types: names must be unique")
    if prompt is not None and model is None:
        raise ValueError(f"{MODULE}: prompt: is only used with a model")
    if patterns is None and model is None:
        raise ValueError(
            f"{MODULE}: method: give patterns (on the types or as patterns=), a model, or both"
        )
    require_attempts(attempts, MODULE)


@block(
    role="extract",
    description="Extract entities and slots (with positions)",
    settings=[library_setting],
)
async def extract(
    ctx: Context,
    text: str,
    types: Sequence[EntityType | str],
    *,
    patterns: PatternTable | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
    library: PatternTable | None = None,
) -> Extraction:
    """Find ``types`` with patterns, a model or both; ``library`` adds patterns by type name."""
    require_bounded_text(MODULE, "text", text)
    types = types_of(types)
    if patterns is not None:
        require_pattern_table(MODULE, "patterns", patterns, entry="type")
    if library is not None:
        require_pattern_table(MODULE, "library", library, entry="type")
    patterns = declared_patterns(types, patterns, library)
    require_consistent_arguments(types, patterns, model, prompt, attempts=attempts)
    found: tuple[Entity, ...] = ()
    if patterns is not None:
        found += extract_by_patterns(text, types, patterns)
    if model is not None:
        found += await extract_by_model(ctx, model, text, types, prompt=prompt, attempts=attempts)
    return Extraction(distinct_in_reading_order(found))
