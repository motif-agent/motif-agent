from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.classify.service import (
    Classification,
    Label,
    LabelVectors,
    classify_by_embedding,
    classify_by_model,
    classify_by_rules,
    labels_of,
    no_method,
    require_consistent_arguments,
)
from tystio.agent.blocks.common import PatternTable
from tystio.agent.blocks.repository.model import ModelProvider
from tystio.agent.sdk import Context, block

MODULE = "blocks/classify/block.py"

DECIDED_BY = "decided_by"


def require_comparable_vectors(label_vectors: LabelVectors, labels: Sequence[Label]) -> None:
    if not label_vectors:
        raise ValueError(f"{MODULE}: label_vectors: must not be empty")
    if not set(label_vectors) <= {label.name for label in labels}:
        raise ValueError(f"{MODULE}: label_vectors: name a label that is not a candidate")
    if not all(label_vectors.values()):
        raise ValueError(f"{MODULE}: label_vectors: each label needs at least one vector")
    examples = [example for examples in label_vectors.values() for example in examples]
    if len({len(example) for example in examples}) != 1 or not examples[0]:
        raise ValueError(f"{MODULE}: label_vectors: vectors must share one non-zero dimension")
    if not all(any(example) for example in examples):
        raise ValueError(f"{MODULE}: label_vectors: must not hold a zero vector")


def require_consistent_embedding(
    text: str | Mapping[str, Any],
    labels: Sequence[Label],
    embedder: ModelProvider | None,
    label_vectors: LabelVectors | None,
    *,
    minimum_similarity: float | None,
    multiple: bool,
) -> None:
    if embedder is None and label_vectors is not None:
        raise ValueError(f"{MODULE}: label_vectors: is only used with an embedder")
    if embedder is None and minimum_similarity is not None:
        raise ValueError(f"{MODULE}: minimum_similarity: is only used with an embedder")
    if embedder is None:
        return
    if label_vectors is None:
        raise ValueError(f"{MODULE}: embedder: needs label_vectors")
    require_comparable_vectors(label_vectors, labels)
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: embedding needs a string input")
    if minimum_similarity is not None and not -1 <= minimum_similarity <= 1:
        raise ValueError(f"{MODULE}: minimum_similarity: must be from -1 to 1")
    if multiple and minimum_similarity is None:
        raise ValueError(
            f"{MODULE}: multiple: embedding needs minimum_similarity to pick several labels"
        )


@block(
    role="classify",
    description="Choose among candidate labels (intent, sentiment, out-of-scope detection)",
)
async def classify(
    ctx: Context,
    text: str | Mapping[str, Any],
    labels: Sequence[Label | str],
    *,
    rules: PatternTable | None = None,
    embedder: ModelProvider | None = None,
    label_vectors: LabelVectors | None = None,
    minimum_similarity: float | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    multiple: bool = False,
    attempts: int = 1,
) -> Classification:
    labels = labels_of(MODULE, labels)
    require_consistent_arguments(
        MODULE, (text,), labels, rules, model=model, prompt=prompt, attempts=attempts
    )
    require_consistent_embedding(
        text,
        labels,
        embedder,
        label_vectors,
        minimum_similarity=minimum_similarity,
        multiple=multiple,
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
            label_vectors=label_vectors,
            minimum_similarity=minimum_similarity,
            multiple=multiple,
        )
        if similar or model is None:
            ctx.annotate(DECIDED_BY, "embedding")
            return Classification(similar, "embedding")
    if model is None:
        raise no_method(MODULE)
    answered = await classify_by_model(
        ctx, model, text, labels, prompt=prompt, multiple=multiple, attempts=attempts
    )
    ctx.annotate(DECIDED_BY, "model")
    return Classification(answered, "model")
