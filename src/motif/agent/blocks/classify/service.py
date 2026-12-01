import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from motif.agent.blocks.common import BlockInvalid, comparable
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    embed_texts,
    object_schema,
    read_within_attempts,
    unit_confidence,
)
from motif.agent.sdk import Context

DecidedBy = Literal["rules", "embedding", "model"]
Rules = Mapping[str, Sequence[str]]
LabelVectors = Mapping[str, Sequence[Sequence[float]]]
SINGLE_FIELD = "label"
MULTIPLE_FIELD = "labels"
BATCH_FIELD = "results"
SINGLE_PROMPT = (
    "Classify the input into one of the given labels. "
    "Answer null as the label when none of them fits."
)
MULTIPLE_PROMPT = "List every given label that applies to the input, or none."
BATCH_PROMPT = (
    "Classify each input, in order, into one of the given labels. "
    "Answer null as the label of an input when none of them fits."
)
CONFIDENCE_SCHEMA = {"type": ["number", "null"], "minimum": 0, "maximum": 1}


class ClassificationInvalid(BlockInvalid): ...


@dataclass(frozen=True)
class Label:
    name: str
    description: str = ""


@dataclass(frozen=True)
class Choice:
    name: str
    confidence: float | None = None


@dataclass(frozen=True)
class Classification:
    choices: tuple[Choice, ...]
    decided_by: DecidedBy

    @property
    def label(self) -> str | None:
        return self.choices[0].name if self.choices else None

    @property
    def confidence(self) -> float | None:
        return self.choices[0].confidence if self.choices else None

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(choice.name for choice in self.choices)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "labels": list(self.labels),
            "confidence": self.confidence,
            "choices": [
                {"name": choice.name, "confidence": choice.confidence} for choice in self.choices
            ],
            "decided_by": self.decided_by,
        }


def classify_by_rules(
    text: str, labels: Sequence[Label], rules: Rules, *, multiple: bool
) -> tuple[Choice, ...]:
    matched = [
        Choice(label.name)
        for label in labels
        if any(re.search(pattern, text) for pattern in rules.get(label.name, ()))
    ]
    return tuple(matched if multiple else matched[:1])


def confidence_of(value: Any) -> float | None:
    return unit_confidence(value, ClassificationInvalid, "blocks/classify/service.py")


def candidate_choice(answer: Any, confidence: Any, candidates: Mapping[str, str]) -> Choice:
    if not isinstance(answer, str) or comparable(answer) not in candidates:
        raise ClassificationInvalid(
            "blocks/classify/service.py: label: model answered outside the candidate labels"
        )
    return Choice(candidates[comparable(answer)], confidence_of(confidence))


def require_field(response: Mapping[str, Any], field: str) -> Any:
    if field not in response:
        raise ClassificationInvalid(
            f"blocks/classify/service.py: label: response has no '{field}' field"
        )
    return response[field]


def single_choice(response: Mapping[str, Any], candidates: Mapping[str, str]) -> tuple[Choice, ...]:
    answer = require_field(response, SINGLE_FIELD)
    if answer is None:
        return ()
    return (candidate_choice(answer, response.get("confidence"), candidates),)


def multiple_choices(
    response: Mapping[str, Any], candidates: Mapping[str, str]
) -> tuple[Choice, ...]:
    answers = require_field(response, MULTIPLE_FIELD)
    if not isinstance(answers, list):
        raise ClassificationInvalid(
            f"blocks/classify/service.py: label: '{MULTIPLE_FIELD}' must be a list"
        )
    choices: dict[str, Choice] = {}
    for answer in answers:
        detailed = answer if isinstance(answer, dict) else {"name": answer}
        choice = candidate_choice(detailed.get("name"), detailed.get("confidence"), candidates)
        choices.setdefault(choice.name, choice)
    return tuple(choices.values())


def batch_choices(
    response: Mapping[str, Any], candidates: Mapping[str, str], expected: int
) -> tuple[tuple[Choice, ...], ...]:
    answers = response.get(BATCH_FIELD)
    if not isinstance(answers, list) or len(answers) != expected:
        raise ClassificationInvalid(
            f"blocks/classify/service.py: results: '{BATCH_FIELD}' must list one item per input"
        )
    if not all(isinstance(answer, dict) for answer in answers):
        raise ClassificationInvalid(
            "blocks/classify/service.py: results: each item must be an object"
        )
    return tuple(single_choice(answer, candidates) for answer in answers)


def described(labels: Sequence[Label]) -> list[dict[str, str]]:
    return [{"name": label.name, "description": label.description} for label in labels]


def single_schema(labels: Sequence[Label]) -> dict[str, Any]:
    names: list[str | None] = [label.name for label in labels]
    return object_schema(
        {SINGLE_FIELD: {"enum": [*names, None]}, "confidence": CONFIDENCE_SCHEMA}, [SINGLE_FIELD]
    )


def multiple_schema(labels: Sequence[Label]) -> dict[str, Any]:
    names = [label.name for label in labels]
    return object_schema(
        {MULTIPLE_FIELD: {"type": "array", "items": {"enum": names}, "uniqueItems": True}},
        [MULTIPLE_FIELD],
    )


def batch_schema(labels: Sequence[Label], count: int) -> dict[str, Any]:
    results = {
        "type": "array",
        "items": single_schema(labels),
        "minItems": count,
        "maxItems": count,
    }
    return object_schema({BATCH_FIELD: results}, [BATCH_FIELD])


def candidates_of(labels: Sequence[Label]) -> dict[str, str]:
    return {comparable(label.name): label.name for label in labels}


async def classify_by_model(
    ctx: Context,
    model: ModelProvider,
    subject: Any,
    labels: Sequence[Label],
    prompt: str,
    *,
    multiple: bool,
    attempts: int,
) -> tuple[Choice, ...]:
    request = ModelRequest(
        prompt or (MULTIPLE_PROMPT if multiple else SINGLE_PROMPT),
        subject,
        {"labels": described(labels), "multiple": multiple},
        multiple_schema(labels) if multiple else single_schema(labels),
    )
    candidates = candidates_of(labels)
    read = multiple_choices if multiple else single_choice
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: read(response, candidates),
        (ClassificationInvalid,),
        attempts,
    )


async def classify_batch_by_model(
    ctx: Context,
    model: ModelProvider,
    subjects: Sequence[Any],
    labels: Sequence[Label],
    prompt: str,
    *,
    attempts: int,
) -> tuple[tuple[Choice, ...], ...]:
    request = ModelRequest(
        prompt or BATCH_PROMPT,
        list(subjects),
        {"labels": described(labels), "multiple": False, "batch": True},
        batch_schema(labels, len(subjects)),
    )
    candidates = candidates_of(labels)
    return await read_within_attempts(
        ctx,
        model,
        request,
        lambda response: batch_choices(response, candidates, len(subjects)),
        (ClassificationInvalid,),
        attempts,
    )


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    product = sum(one * other for one, other in zip(left, right, strict=True))
    return product / math.hypot(*left) / math.hypot(*right)


def require_comparable(embedded: Sequence[float], label_vectors: LabelVectors) -> None:
    dimensions = {len(example) for examples in label_vectors.values() for example in examples}
    if dimensions != {len(embedded)}:
        raise ClassificationInvalid(
            "blocks/classify/service.py: embedding: input vector differs in dimension "
            "from the label vectors"
        )
    if not any(embedded):
        raise ClassificationInvalid(
            "blocks/classify/service.py: embedding: input vector must not be a zero vector"
        )


async def classify_by_embedding(
    ctx: Context,
    embedder: ModelProvider,
    text: str,
    labels: Sequence[Label],
    label_vectors: LabelVectors,
    *,
    minimum_similarity: float | None,
    multiple: bool,
) -> tuple[Choice, ...]:
    (embedded,) = await embed_texts(ctx, embedder, [text])
    require_comparable(embedded, label_vectors)
    similarities = [
        (
            label.name,
            max(cosine_similarity(embedded, example) for example in label_vectors[label.name]),
        )
        for label in labels
        if label.name in label_vectors
    ]
    ranked = sorted(similarities, key=lambda scored: -scored[1])
    passed = [
        scored for scored in ranked if minimum_similarity is None or scored[1] >= minimum_similarity
    ]
    return tuple(
        Choice(name, min(1.0, max(0.0, similarity)))
        for name, similarity in (passed if multiple else passed[:1])
    )
