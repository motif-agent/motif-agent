from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.answer.service import (
    ANSWER_PROMPT,
    Answer,
    answer_by_model,
    answer_request,
)
from tystio.agent.blocks.common import MAX_TEXT_CHARS, require_bounded_count, require_bounded_text
from tystio.agent.blocks.repository.model import ModelProvider, require_attempts
from tystio.agent.blocks.repository.search import Document
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.sdk import Context, block

MODULE = "blocks/answer/block.py"


def require_consistent_arguments(
    question: str, documents: Sequence[Document], attempts: int
) -> None:
    require_nonempty_text(MODULE, "question", question)
    require_bounded_text(MODULE, "question", question)
    require_bounded_count(MODULE, "documents", documents)
    if not all(isinstance(document, Document) for document in documents):
        raise ValueError(f"{MODULE}: documents: every item must be a Document")
    if sum(len(document.text) for document in documents) > MAX_TEXT_CHARS:
        raise ValueError(
            f"{MODULE}: documents: their texts must not exceed {MAX_TEXT_CHARS} characters in all"
        )
    if len({document.id for document in documents}) != len(documents):
        raise ValueError(f"{MODULE}: documents: identifiers must be unique")
    require_attempts(attempts, MODULE)


@block(
    role="answer",
    description="Answer from documents with every claim citing a verbatim quote",
)
async def answer(
    ctx: Context,
    question: str,
    documents: Sequence[Document],
    *,
    model: ModelProvider,
    prompt: str | None = None,
    parameters: Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> Answer:
    require_consistent_arguments(question, documents, attempts)
    if not documents:
        ctx.annotate("outcome", "abstained")
        return Answer(None, ())
    request = answer_request(prompt or ANSWER_PROMPT, question, documents, parameters or {})
    answered = await answer_by_model(ctx, model, request, documents, attempts=attempts)
    ctx.annotate("outcome", "abstained" if answered.abstained else "answered")
    return answered
