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
from motif.agent.blocks.extract.settings import library as library_setting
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


def declared_patterns(
    types: Sequence[EntityType], patterns: Patterns | None, library: Patterns | None = None
) -> Patterns | None:
    """The patterns of each candidate type: its own, then ``patterns``, then ``library``.

    ``patterns`` may only name candidate types. ``library`` is a collection by type name, such
    as a profile gives: only the candidate types are taken from it.
    """
    if patterns is not None and not set(patterns) <= {entity_type.name for entity_type in types}:
        raise ValueError("blocks/extract/block.py: patterns: name a type that is not a candidate")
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
    if patterns is not None:
        require_compilable(patterns)
    if prompt is not None and model is None:
        raise ValueError("blocks/extract/block.py: prompt: is only used with a model")
    if patterns is None and model is None:
        raise ValueError(
            "blocks/extract/block.py: method: give patterns (on the types or as patterns=), "
            "a model, or both"
        )
    require_attempts(attempts, "blocks/extract/block.py")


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
    patterns: Patterns | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
    library: Patterns | None = None,
) -> Extraction:
    """Find entities of ``types`` with patterns, a model, or both.

    ``library`` holds patterns by type name for many types, given here or by the runtime's
    profile (``extract.library``); the candidate types take theirs from it.
    """
    types = types_of(types)
    if library is not None:
        require_compilable(library)
    patterns = declared_patterns(types, patterns, library)
    require_consistent_arguments(types, patterns, model, prompt, attempts)
    found: tuple[Entity, ...] = ()
    if patterns is not None:
        found += extract_by_patterns(text, types, patterns)
    if model is not None:
        found += await extract_by_model(ctx, model, text, types, prompt or "", attempts=attempts)
    return Extraction(distinct_in_reading_order(found))
