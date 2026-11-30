from collections.abc import Sequence

from motif.agent.blocks.pack_context.service import Measure, Packed, packed
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context, block


def is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def require_consistent_arguments(
    documents: Sequence[Document], budget: int, per_document: int, limit: int | None
) -> None:
    if not is_count(budget) or budget < 1:
        raise ValueError("blocks/pack_context/block.py: budget: must be a positive integer")
    if not is_count(per_document) or per_document < 0:
        raise ValueError("blocks/pack_context/block.py: per_document: must not be negative")
    if limit is not None and (not is_count(limit) or limit < 1):
        raise ValueError("blocks/pack_context/block.py: limit: must be at least 1")
    if not all(isinstance(document, Document) for document in documents):
        raise ValueError("blocks/pack_context/block.py: documents: every item must be a Document")


@block(
    role="pack_context",
    description="Fit ranked documents into a context budget, dropping duplicates first",
)
async def pack_context(
    ctx: Context,
    documents: Sequence[Document],
    *,
    budget: int,
    measure: Measure = len,
    per_document: int = 0,
    limit: int | None = None,
) -> Packed:
    require_consistent_arguments(documents, budget, per_document, limit)
    result = packed(documents, budget, measure, per_document, limit)
    if any(dropped.reason == "over_budget" for dropped in result.dropped):
        ctx.annotate("budget", "exhausted")
    return result
