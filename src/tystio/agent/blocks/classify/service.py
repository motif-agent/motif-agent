import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from tystio.agent.blocks.common import (
    BlockInvalid,
    PatternTable,
    comparable,
    require_bounded_text,
    require_pattern_table,
)
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    embed_texts,
    object_schema,
    read_within_attempts,
    require_attempts,
    unit_confidence,
)
from tystio.agent.sdk import Context

MODULE = "blocks/classify/service.py"

DecidedBy = Literal["rules", "embedding", "model"]
LabelVectors = Mapping[str, Sequence[Sequence[float]]]
SINGLE_FIELD = "label"
MULTIPLE_FIELD = "labels"
SINGLE_PROMPT = (
    "Classify the input into one of the given labels. "
    "Answer null as the label when none of them fits."
)
MULTIPLE_PROMPT = "List every given label that applies to the input, or none."
CONFIDENCE_SCHEMA = MappingProxyType({"type": ["number", "null"], "minimum": 0, "maximum": 1})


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


def labels_of(module: str, labels: Sequence[Label | str]) -> tuple[Label, ...]:
    if isinstance(labels, str):
        raise ValueError(f"{module}: labels: must be a sequence, not one string")
    return tuple(Label(label) if isinstance(label, str) else label for label in labels)


def require_consistent_arguments(
    module: str,
    texts: Sequence[str | Mapping[str, Any]],
    labels: Sequence[Label],
    rules: PatternTable | None,
    *,
    model: ModelProvider | None,
    prompt: str | None,
    attempts: int,
) -> None:
    for text in texts:
        if isinstance(text, str):
            require_bounded_text(module, "text", text)
    names = [label.name for label in labels]
    if not names:
        raise ValueError(f"{module}: labels: must not be empty")
    if len({comparable(name) for name in names}) != len(names):
        raise ValueError(f"{module}: labels: names must be unique")
    if rules is not None and not set(rules) <= set(names):
        raise ValueError(f"{module}: rules: name a label that is not a candidate")
    if rules is not None:
        require_pattern_table(module, "rules", rules, entry="label")
    if rules is not None and not all(isinstance(text, str) for text in texts):
        raise ValueError(f"{module}: text: rules need a string input")
    if prompt is not None and model is None:
        raise ValueError(f"{module}: prompt: is only used with a model")
    require_attempts(attempts, module)


def no_method(module: str) -> ValueError:
    return ValueError(f"{module}: method: give rules, an embedder, or a model")


def classify_by_rules(
    text: str, labels: Sequence[Label], rules: PatternTable, *, multiple: bool
) -> tuple[Choice, ...]:
    matched = [
        Choice(label.name)
        for label in labels
        if any(re.search(pattern, text) for pattern in rules.get(label.name, ()))
    ]
    return tuple(matched if multiple else matched[:1])


def confidence_of(value: Any) -> float | None:
    return unit_confidence(value, ClassificationInvalid, MODULE)


def candidate_choice(answer: Any, confidence: Any, candidates: Mapping[str, str]) -> Choice:
    if not isinstance(answer, str) or comparable(answer) not in candidates:
        raise ClassificationInvalid(f"{MODULE}: label: model answered outside the candidate labels")
    return Choice(candidates[comparable(answer)], confidence_of(confidence))


def require_field(response: Mapping[str, Any], field: str) -> Any:
    if field not in response:
        raise ClassificationInvalid(f"{MODULE}: label: response has no '{field}' field")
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
        raise ClassificationInvalid(f"{MODULE}: label: '{MULTIPLE_FIELD}' must be a list")
    choices: dict[str, Choice] = {}
    for answer in answers:
        detailed = answer if isinstance(answer, dict) else {"name": answer}
        choice = candidate_choice(detailed.get("name"), detailed.get("confidence"), candidates)
        choices.setdefault(choice.name, choice)
    return tuple(choices.values())


def described(labels: Sequence[Label]) -> list[dict[str, str]]:
    return [{"name": label.name, "description": label.description} for label in labels]


def single_schema(labels: Sequence[Label]) -> dict[str, Any]:
    names: list[str | None] = [label.name for label in labels]
    return object_schema(
        {SINGLE_FIELD: {"enum": [*names, None]}, "confidence": dict(CONFIDENCE_SCHEMA)},
        [SINGLE_FIELD],
    )


def multiple_schema(labels: Sequence[Label]) -> dict[str, Any]:
    names = [label.name for label in labels]
    return object_schema(
        {MULTIPLE_FIELD: {"type": "array", "items": {"enum": names}, "uniqueItems": True}},
        [MULTIPLE_FIELD],
    )


def candidates_of(labels: Sequence[Label]) -> dict[str, str]:
    return {comparable(label.name): label.name for label in labels}


async def classify_by_model(
    ctx: Context,
    model: ModelProvider,
    subject: Any,
    labels: Sequence[Label],
    *,
    prompt: str | None,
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
        rejections=(ClassificationInvalid,),
        attempts=attempts,
    )


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    product = sum(one * other for one, other in zip(left, right, strict=True))
    return product / math.hypot(*left) / math.hypot(*right)


def require_comparable(embedded: Sequence[float], label_vectors: LabelVectors) -> None:
    dimensions = {len(example) for examples in label_vectors.values() for example in examples}
    if dimensions != {len(embedded)}:
        raise ClassificationInvalid(
            f"{MODULE}: embedding: input vector differs in dimension from the label vectors"
        )
    if not any(embedded):
        raise ClassificationInvalid(f"{MODULE}: embedding: input vector must not be a zero vector")


async def classify_by_embedding(
    ctx: Context,
    embedder: ModelProvider,
    text: str,
    labels: Sequence[Label],
    *,
    label_vectors: LabelVectors,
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
