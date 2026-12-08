import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from motif.agent.blocks.common import BlockInvalid, comparable
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
    unit_confidence,
)
from motif.agent.sdk import Context
from motif.agent.sdk.profile import Setting

FoundBy = Literal["patterns", "model"]
Patterns = Mapping[str, Sequence[str]]
ENTITIES_FIELD = "entities"
EXTRACT_PROMPT = (
    "Find every entity of the given types in the input text. Copy each entity's text exactly "
    "as it appears; give start and end character offsets when you know them."
)


class ExtractionInvalid(BlockInvalid): ...


@dataclass(frozen=True)
class EntityType:
    name: str
    description: str = ""
    patterns: Sequence[str] = ()

    def __post_init__(self) -> None:
        if isinstance(self.patterns, str):
            raise ValueError(
                "blocks/extract/service.py: patterns: must be a sequence of patterns, not a string"
            )
        object.__setattr__(self, "patterns", tuple(self.patterns))


@dataclass(frozen=True)
class Entity:
    type: str
    text: str
    start: int
    end: int
    confidence: float | None
    found_by: FoundBy


@dataclass(frozen=True)
class Extraction:
    entities: tuple[Entity, ...]

    def of(self, type_name: str) -> tuple[Entity, ...]:
        wanted = comparable(type_name)
        return tuple(entity for entity in self.entities if comparable(entity.type) == wanted)

    def first(self, type_name: str) -> Entity | None:
        return next(iter(self.of(type_name)), None)


def distinct_in_reading_order(entities: Iterable[Entity]) -> tuple[Entity, ...]:
    distinct: dict[tuple[str, int, int], Entity] = {}
    for entity in entities:
        distinct.setdefault((entity.type, entity.start, entity.end), entity)
    return tuple(sorted(distinct.values(), key=lambda entity: (entity.start, entity.end)))


def extract_by_patterns(
    text: str, types: Sequence[EntityType], patterns: Patterns
) -> tuple[Entity, ...]:
    return tuple(
        Entity(entity_type.name, match.group(0), match.start(), match.end(), None, "patterns")
        for entity_type in types
        for pattern in patterns.get(entity_type.name, ())
        for match in re.finditer(pattern, text)
        if match.group(0)
    )


def confidence_of(value: Any) -> float | None:
    return unit_confidence(value, ExtractionInvalid, "blocks/extract/service.py")


def candidate_type(answer: Any, candidates: Mapping[str, str]) -> str:
    if not isinstance(answer, str) or comparable(answer) not in candidates:
        raise ExtractionInvalid(
            "blocks/extract/service.py: type: model answered outside the candidate types"
        )
    return candidates[comparable(answer)]


def text_of(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ExtractionInvalid("blocks/extract/service.py: text: must be a non-empty string")
    return value


def occurrences(source: str, entity_text: str) -> list[int]:
    found: list[int] = []
    start = source.find(entity_text)
    while start >= 0:
        found.append(start)
        start = source.find(entity_text, start + len(entity_text))
    return found


def is_position(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def checked_span(source: str, entity_text: str, start: Any, end: Any) -> tuple[int, int]:
    if not is_position(start) or not is_position(end) or not 0 <= start <= end <= len(source):
        raise ExtractionInvalid(
            "blocks/extract/service.py: position: start and end must be integers inside the source"
        )
    if source[start:end] != entity_text:
        raise ExtractionInvalid(
            "blocks/extract/service.py: position: span does not hold the entity text"
        )
    return start, end


@dataclass(frozen=True)
class Mention:
    type: str
    text: str
    start: Any
    end: Any
    confidence: float | None

    @property
    def positioned(self) -> bool:
        return self.start is not None or self.end is not None


def answered_mention(answer: Any, candidates: Mapping[str, str]) -> Mention:
    detailed = answer if isinstance(answer, dict) else {}
    return Mention(
        candidate_type(detailed.get("type"), candidates),
        text_of(detailed.get("text")),
        detailed.get("start"),
        detailed.get("end"),
        confidence_of(detailed.get("confidence")),
    )


def placed(source: str, mentions: Sequence[Mention]) -> tuple[Entity, ...]:
    spans: dict[int, tuple[int, int]] = {
        index: checked_span(source, mention.text, mention.start, mention.end)
        for index, mention in enumerate(mentions)
        if mention.positioned
    }
    claimed = {(mentions[index].type, *span) for index, span in spans.items()}
    found: dict[str, list[int]] = {}
    for index, mention in enumerate(mentions):
        if mention.positioned:
            continue
        if mention.text not in found:
            found[mention.text] = occurrences(source, mention.text)
        starts = found[mention.text]
        if not starts:
            raise ExtractionInvalid(
                "blocks/extract/service.py: text: model answered a value that is not in the source"
            )
        width = len(mention.text)
        start = next(
            (start for start in starts if (mention.type, start, start + width) not in claimed),
            starts[0],
        )
        spans[index] = (start, start + width)
        claimed.add((mention.type, start, start + width))
    return tuple(
        Entity(mention.type, mention.text, *spans[index], mention.confidence, "model")
        for index, mention in enumerate(mentions)
    )


def answered_entities(
    response: Mapping[str, Any], source: str, candidates: Mapping[str, str]
) -> tuple[Entity, ...]:
    answers = response.get(ENTITIES_FIELD)
    if not isinstance(answers, list):
        raise ExtractionInvalid(
            f"blocks/extract/service.py: entities: response needs a '{ENTITIES_FIELD}' list"
        )
    return placed(source, [answered_mention(answer, candidates) for answer in answers])


def entities_schema(types: Sequence[EntityType]) -> dict[str, Any]:
    entity = object_schema(
        {
            "type": {"enum": [entity_type.name for entity_type in types]},
            "text": {"type": "string", "minLength": 1},
            "start": {"type": ["integer", "null"], "minimum": 0},
            "end": {"type": ["integer", "null"], "minimum": 0},
            "confidence": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
        },
        ["type", "text"],
    )
    return object_schema({ENTITIES_FIELD: {"type": "array", "items": entity}}, [ENTITIES_FIELD])


async def extract_by_model(
    ctx: Context,
    model: ModelProvider,
    text: str,
    types: Sequence[EntityType],
    prompt: str,
    *,
    attempts: int,
) -> tuple[Entity, ...]:
    described = [
        {"name": entity_type.name, "description": entity_type.description} for entity_type in types
    ]
    request = ModelRequest(
        prompt or EXTRACT_PROMPT, text, {"types": described}, entities_schema(types)
    )
    candidates = {comparable(entity_type.name): entity_type.name for entity_type in types}
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: answered_entities(response, text, candidates),
        (ExtractionInvalid,),
        attempts,
    )


def require_library(value: Patterns) -> None:
    if not hasattr(value, "items"):
        raise ValueError("blocks/extract/service.py: must map type names to patterns")
    for name, expressions in value.items():
        if not isinstance(name, str) or not name:
            raise ValueError("blocks/extract/service.py: type names must be non-empty strings")
        if isinstance(expressions, str) or not all(isinstance(e, str) for e in expressions):
            raise ValueError(
                f"blocks/extract/service.py: type '{name}' must have a sequence of pattern strings"
            )


library: Setting[Patterns] = Setting("extract.library", check=require_library)
