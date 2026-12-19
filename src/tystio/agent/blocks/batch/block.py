import itertools
from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.batch.service import classify_by_model
from tystio.agent.blocks.classify.service import (
    Choice,
    Classification,
    Label,
    classify_by_rules,
    labels_of,
    no_method,
    require_consistent_arguments,
)
from tystio.agent.blocks.common import (
    MAX_TEXT_CHARS,
    PatternTable,
    require_bounded_count,
)
from tystio.agent.blocks.repository.model import ModelProvider
from tystio.agent.kernel.checks import require_count
from tystio.agent.kernel.digest import canonical_json
from tystio.agent.sdk import Context, block

MODULE = "blocks/batch/block.py"


def key_of(subject: str | Mapping[str, Any]) -> str:
    try:
        written = canonical_json(subject)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{MODULE}: texts: every input must be a JSON value") from error
    if len(written) > MAX_TEXT_CHARS:
        raise ValueError(
            f"{MODULE}: texts: an input's JSON form must not exceed {MAX_TEXT_CHARS} characters"
        )
    return written


def batches[T](items: Sequence[T], size: int | None) -> list[Sequence[T]]:
    return [items] if size is None else list(itertools.batched(items, size))


@block(
    role="batch.classify",
    description="Classify many inputs by rules first and ask the model about the rest in batches",
)
async def classify(
    ctx: Context,
    texts: Sequence[str | Mapping[str, Any]],
    labels: Sequence[Label | str],
    *,
    rules: PatternTable | None = None,
    model: ModelProvider | None = None,
    prompt: str | None = None,
    attempts: int = 1,
    batch_size: int | None = None,
) -> tuple[Classification, ...]:
    require_bounded_count(MODULE, "texts", texts)
    labels = labels_of(MODULE, labels)
    require_consistent_arguments(
        MODULE, texts, labels, rules, model=model, prompt=prompt, attempts=attempts
    )
    if rules is None and model is None:
        raise no_method(MODULE)
    if batch_size is not None:
        require_count(MODULE, "batch_size", batch_size, at_least=1)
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
            ctx, model, subjects, labels, prompt=prompt, attempts=attempts
        )
        answered.update(zip(batch, choices, strict=True))
    return tuple(
        Classification(choices, "rules")
        if choices
        else Classification(answered[key_of(text)], "model")
        for text, choices in zip(texts, matched, strict=True)
    )
