from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.answer.service import Answer, answer_by_model, answer_request
from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context, block

DEFAULT_PROMPT = (
    "Answer the question using only the given documents. Return a JSON object with 'text', "
    "the answer or null when the documents do not contain it, and 'claims', a list of objects "
    "with 'text' and 'citations'. Each citation names a document 'evidence_id' and a 'quote' "
    "copied word for word from that document."
)


def require_consistent_arguments(
    question: str, documents: Sequence[Document], attempts: int
) -> None:
    if not isinstance(question, str) or not question.strip():
        raise ValueError("blocks/answer/block.py: question: must be a non-empty string")
    if not all(isinstance(document, Document) for document in documents):
        raise ValueError("blocks/answer/block.py: documents: every item must be a Document")
    if len({document.id for document in documents}) != len(documents):
        raise ValueError("blocks/answer/block.py: documents: identifiers must be unique")
    require_attempts(attempts, "blocks/answer/block.py")


@block(
    role="answer",
    description="Answer from documents with every claim citing a verbatim quote",
)
async def answer(
    ctx: Context,
    model: ModelProvider,
    question: str,
    documents: Sequence[Document],
    *,
    prompt: str | None = None,
    parameters: Mapping[str, Any] | None = None,
    attempts: int = 1,
) -> Answer:
    require_consistent_arguments(question, documents, attempts)
    if not documents:
        ctx.annotate("outcome", "abstained")
        return Answer(None, ())
    request = answer_request(prompt or DEFAULT_PROMPT, question, documents, parameters or {})
    answered = await answer_by_model(ctx, model, request, documents, attempts)
    ctx.annotate("outcome", "abstained" if answered.abstained else "answered")
    return answered
