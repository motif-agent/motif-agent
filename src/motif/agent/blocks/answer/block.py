from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.answer.service import (
    ANSWER_PROMPT,
    Answer,
    answer_by_model,
    answer_request,
)
from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context, block

MODULE = "blocks/answer/block.py"


def require_consistent_arguments(
    question: str, documents: Sequence[Document], attempts: int
) -> None:
    if not isinstance(question, str) or not question.strip():
        raise ValueError(f"{MODULE}: question: must be a non-empty string")
    if not all(isinstance(document, Document) for document in documents):
        raise ValueError(f"{MODULE}: documents: every item must be a Document")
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
