import itertools
import json
from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.batch.service import classify_by_model
from motif.agent.blocks.classify.block import labels_of, no_method, require_consistent_arguments
from motif.agent.blocks.classify.service import (
    Choice,
    Classification,
    Label,
    Rules,
    classify_by_rules,
)
from motif.agent.blocks.repository.model import ModelProvider
from motif.agent.sdk import Context, block


def key_of(subject: str | Mapping[str, Any]) -> str:
    try:
        return json.dumps(subject, sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "blocks/batch/block.py: texts: every input must be a JSON value"
        ) from error


def batches[T](items: Sequence[T], size: int | None) -> list[Sequence[T]]:
    if size is None or not items:
        return [items] if items else []
    return list(itertools.batched(items, size))


@block(
    role="batch.classify",
    description="Classify many inputs by rules first and ask the model about the rest in batches",
)
async def classify(
    ctx: Context,
    texts: Sequence[str | Mapping[str, Any]],
    labels: Sequence[Label | str],
    *,
    rules: Rules | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
    batch_size: int | None = None,
) -> tuple[Classification, ...]:
    labels = labels_of(labels)
    require_consistent_arguments(texts, labels, rules, model, prompt, attempts)
    if rules is None and model is None:
        raise no_method()
    if batch_size is not None and (isinstance(batch_size, bool) or batch_size < 1):
        raise ValueError("blocks/batch/block.py: batch_size: must be at least 1")
    matched = [
        classify_by_rules(text, labels, rules, multiple=False)
        if rules is not None and isinstance(text, str)
        else ()
        for text in texts
    ]
    remaining = {
        key_of(text): text for text, choices in zip(texts, matched, strict=True) if not choices
    }
    if model is None or not remaining:
        return tuple(Classification(choices, "rules") for choices in matched)
    answered: dict[str, tuple[Choice, ...]] = {}
    for batch in batches(list(remaining), batch_size):
        subjects = [remaining[key] for key in batch]
        choices = await classify_by_model(
            ctx, model, subjects, labels, prompt or "", attempts=attempts
        )
        answered.update(zip(batch, choices, strict=True))
    return tuple(
        Classification(choices, "rules")
        if choices
        else Classification(answered[key_of(text)], "model")
        for text, choices in zip(texts, matched, strict=True)
    )
