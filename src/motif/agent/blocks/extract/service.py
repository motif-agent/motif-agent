import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from motif.agent.blocks.common import comparable
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    read_within_attempts,
    unit_confidence,
)
from motif.agent.sdk import Context, SdkError

FoundBy = Literal["patterns", "model"]
Patterns = Mapping[str, Sequence[str]]
ENTITIES_FIELD = "entities"


class ExtractionInvalid(SdkError): ...


@dataclass(frozen=True)
class EntityType:
    name: str
    description: str = ""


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


def position_of(source: str, entity_text: str, start: Any, end: Any) -> tuple[int, int]:
    if start is None and end is None:
        found = source.find(entity_text)
        if found < 0:
            raise ExtractionInvalid(
                "blocks/extract/service.py: text: model answered a value that is not in the source"
            )
        return found, found + len(entity_text)
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
        or not 0 <= start <= end <= len(source)
    ):
        raise ExtractionInvalid(
            "blocks/extract/service.py: position: start and end must be integers inside the source"
        )
    if source[start:end] != entity_text:
        raise ExtractionInvalid(
            "blocks/extract/service.py: position: span does not hold the entity text"
        )
    return start, end


def answered_entity(answer: Any, source: str, candidates: Mapping[str, str]) -> Entity:
    detailed = answer if isinstance(answer, dict) else {}
    type_name = candidate_type(detailed.get("type"), candidates)
    entity_text = text_of(detailed.get("text"))
    start, end = position_of(source, entity_text, detailed.get("start"), detailed.get("end"))
    return Entity(
        type_name, entity_text, start, end, confidence_of(detailed.get("confidence")), "model"
    )


def answered_entities(
    response: Mapping[str, Any], source: str, candidates: Mapping[str, str]
) -> tuple[Entity, ...]:
    answers = response.get(ENTITIES_FIELD)
    if not isinstance(answers, list):
        raise ExtractionInvalid(
            f"blocks/extract/service.py: entities: response needs a '{ENTITIES_FIELD}' list"
        )
    return tuple(answered_entity(answer, source, candidates) for answer in answers)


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
    request = ModelRequest(prompt, text, {"types": described})
    candidates = {comparable(entity_type.name): entity_type.name for entity_type in types}
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: answered_entities(response, text, candidates),
        (ExtractionInvalid,),
        attempts,
    )
