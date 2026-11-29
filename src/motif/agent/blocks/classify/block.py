from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.classify.service import (
    Classification,
    Label,
    LabelVectors,
    Rules,
    classify_batch_by_model,
    classify_by_embedding,
    classify_by_model,
    classify_by_rules,
)
from motif.agent.blocks.common import comparable, compiled_pattern
from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.sdk import Context, block

DECIDED_BY = "decided_by"


def require_compilable(rules: Rules) -> None:
    for name, patterns in rules.items():
        for pattern in patterns:
            compiled_pattern(
                pattern, f"blocks/classify/block.py: rules: label '{name}' has an invalid pattern"
            )


def require_consistent_arguments(
    texts: Sequence[str | Mapping[str, Any]],
    labels: Sequence[Label],
    rules: Rules | None,
    model: ModelProvider | None,
    prompt: str | None,
    attempts: int,
) -> None:
    names = [label.name for label in labels]
    if not names:
        raise ValueError("blocks/classify/block.py: labels: must not be empty")
    if len({comparable(name) for name in names}) != len(names):
        raise ValueError("blocks/classify/block.py: labels: names must be unique")
    if rules is not None and not set(rules) <= set(names):
        raise ValueError("blocks/classify/block.py: rules: name a label that is not a candidate")
    if rules is not None:
        require_compilable(rules)
    if rules is not None and not all(isinstance(text, str) for text in texts):
        raise ValueError("blocks/classify/block.py: text: rules need a string input")
    if prompt is not None and model is None:
        raise ValueError("blocks/classify/block.py: prompt: is only used with a model")
    require_attempts(attempts, "blocks/classify/block.py")


def require_comparable_vectors(label_vectors: LabelVectors, labels: Sequence[Label]) -> None:
    if not label_vectors:
        raise ValueError("blocks/classify/block.py: label_vectors: must not be empty")
    if not set(label_vectors) <= {label.name for label in labels}:
        raise ValueError(
            "blocks/classify/block.py: label_vectors: name a label that is not a candidate"
        )
    if not all(label_vectors.values()):
        raise ValueError(
            "blocks/classify/block.py: label_vectors: each label needs at least one vector"
        )
    examples = [example for examples in label_vectors.values() for example in examples]
    if len({len(example) for example in examples}) != 1 or not examples[0]:
        raise ValueError(
            "blocks/classify/block.py: label_vectors: vectors must share one non-zero dimension"
        )
    if not all(any(example) for example in examples):
        raise ValueError("blocks/classify/block.py: label_vectors: must not hold a zero vector")


def require_consistent_embedding(
    text: str | Mapping[str, Any],
    labels: Sequence[Label],
    embedder: ModelProvider | None,
    label_vectors: LabelVectors | None,
    minimum_similarity: float | None,
    multiple: bool,
) -> None:
    if embedder is None and label_vectors is not None:
        raise ValueError("blocks/classify/block.py: label_vectors: is only used with an embedder")
    if embedder is None and minimum_similarity is not None:
        raise ValueError(
            "blocks/classify/block.py: minimum_similarity: is only used with an embedder"
        )
    if embedder is None:
        return
    if label_vectors is None:
        raise ValueError("blocks/classify/block.py: embedder: needs label_vectors")
    require_comparable_vectors(label_vectors, labels)
    if not isinstance(text, str):
        raise ValueError("blocks/classify/block.py: text: embedding needs a string input")
    if minimum_similarity is not None and not -1 <= minimum_similarity <= 1:
        raise ValueError("blocks/classify/block.py: minimum_similarity: must be from -1 to 1")
    if multiple and minimum_similarity is None:
        raise ValueError(
            "blocks/classify/block.py: multiple: embedding needs minimum_similarity "
            "to pick several labels"
        )


def no_method() -> ValueError:
    return ValueError("blocks/classify/block.py: method: give rules, an embedder, or a model")


@block(
    role="classify",
    description="Choose among candidate labels (intent, sentiment, out-of-scope detection)",
)
async def classify(
    ctx: Context,
    text: str | Mapping[str, Any],
    labels: Sequence[Label],
    *,
    rules: Rules | None = None,
    embedder: ModelProvider | None = None,
    label_vectors: LabelVectors | None = None,
    minimum_similarity: float | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    multiple: bool = False,
    attempts: int = 1,
) -> Classification:
    require_consistent_arguments((text,), labels, rules, model, prompt, attempts)
    require_consistent_embedding(
        text, labels, embedder, label_vectors, minimum_similarity, multiple
    )
    if rules is not None and isinstance(text, str):
        matched = classify_by_rules(text, labels, rules, multiple=multiple)
        if matched or (embedder is None and model is None):
            ctx.annotate(DECIDED_BY, "rules")
            return Classification(matched, "rules")
    if embedder is not None and label_vectors is not None and isinstance(text, str):
        similar = await classify_by_embedding(
            ctx,
            embedder,
            text,
            labels,
            label_vectors,
            minimum_similarity=minimum_similarity,
            multiple=multiple,
        )
        if similar or model is None:
            ctx.annotate(DECIDED_BY, "embedding")
            return Classification(similar, "embedding")
    if model is None:
        raise no_method()
    answered = await classify_by_model(
        ctx, model, text, labels, prompt or "", multiple=multiple, attempts=attempts
    )
    ctx.annotate(DECIDED_BY, "model")
    return Classification(answered, "model")


@block(
    role="classify_batch",
    description="Classify many inputs by rules first and ask the model about the rest in one call",
)
async def classify_batch(
    ctx: Context,
    texts: Sequence[str | Mapping[str, Any]],
    labels: Sequence[Label],
    *,
    rules: Rules | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
) -> tuple[Classification, ...]:
    require_consistent_arguments(texts, labels, rules, model, prompt, attempts)
    if rules is None and model is None:
        raise no_method()
    matched = [
        classify_by_rules(text, labels, rules, multiple=False)
        if rules is not None and isinstance(text, str)
        else ()
        for text in texts
    ]
    remaining = [text for text, choices in zip(texts, matched, strict=True) if not choices]
    if model is None or not remaining:
        return tuple(Classification(choices, "rules") for choices in matched)
    answered = iter(
        await classify_batch_by_model(
            ctx, model, remaining, labels, prompt or "", attempts=attempts
        )
    )
    return tuple(
        Classification(choices, "rules") if choices else Classification(next(answered), "model")
        for choices in matched
    )
