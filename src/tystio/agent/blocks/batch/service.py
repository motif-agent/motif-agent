from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.classify.service import (
    Choice,
    ClassificationInvalid,
    Label,
    candidates_of,
    described,
    single_choice,
    single_schema,
)
from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
)
from tystio.agent.sdk import Context

MODULE = "blocks/batch/service.py"

BATCH_FIELD = "results"
BATCH_PROMPT = (
    "Classify each input, in order, into one of the given labels. "
    "Answer null as the label of an input when none of them fits."
)


def batch_choices(
    response: Mapping[str, Any], candidates: Mapping[str, str], expected: int
) -> tuple[tuple[Choice, ...], ...]:
    answers = response.get(BATCH_FIELD)
    if not isinstance(answers, list) or len(answers) != expected:
        raise ClassificationInvalid(
            f"{MODULE}: results: '{BATCH_FIELD}' must list one item per input"
        )
    if not all(isinstance(answer, dict) for answer in answers):
        raise ClassificationInvalid(f"{MODULE}: results: each item must be an object")
    return tuple(single_choice(answer, candidates) for answer in answers)


def batch_schema(labels: Sequence[Label], count: int) -> dict[str, Any]:
    results = {
        "type": "array",
        "items": single_schema(labels),
        "minItems": count,
        "maxItems": count,
    }
    return object_schema({BATCH_FIELD: results}, [BATCH_FIELD])


async def classify_by_model(
    ctx: Context,
    model: ModelProvider,
    subjects: Sequence[Any],
    labels: Sequence[Label],
    *,
    prompt: str | None,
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
        rejections=(ClassificationInvalid,),
        attempts=attempts,
    )
