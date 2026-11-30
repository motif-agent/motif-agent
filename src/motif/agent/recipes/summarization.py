from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.chunk import chunk
from motif.agent.blocks.generate import generate
from motif.agent.blocks.parse_document import ParsedDocument
from motif.agent.blocks.repository.model import ModelProvider
from motif.agent.blocks.repository.search import Document
from motif.agent.blocks.values import json_value
from motif.agent.sdk import Context, block

__all__ = ["Summary", "summarize_document"]

MODULE = "recipes/summarization.py"
PART_PROMPT = (
    "Summarize this part of a longer document. Keep names, numbers and dates exactly as written "
    "and add nothing that the part does not say."
)
COMBINE_PROMPT = (
    "Combine these partial summaries of one document, in order, into one summary. Keep names, "
    "numbers and dates exactly as written and add nothing that the summaries do not say."
)


@dataclass(frozen=True)
class Summary:
    text: str
    parts: tuple[str, ...]
    sources: tuple[Document, ...]
    rounds: int

    @property
    def value(self) -> Any:
        return {"text": self.text}

    @property
    def evidence(self) -> tuple[Any, ...]:
        return (json_value(self.sources),)


def require_consistent_arguments(group_size: int, concurrency: int) -> None:
    for target, number, smallest in (
        ("group_size", group_size, 2),
        ("concurrency", concurrency, 1),
    ):
        if isinstance(number, bool) or not isinstance(number, int) or number < smallest:
            raise ValueError(f"{MODULE}: {target}: must be at least {smallest}")


def groups_of(texts: Sequence[str], size: int) -> list[list[str]]:
    return [list(texts[start : start + size]) for start in range(0, len(texts), size)]


@block(
    role="summarization",
    description="Summarize a long document part by part and combine the parts in order",
)
async def summarize_document(
    ctx: Context,
    source: str | Document | ParsedDocument,
    *,
    model: ModelProvider,
    maximum_length: int | None = None,
    document_id: str = "document",
    chunk_size: int = 4000,
    overlap: int = 0,
    group_size: int = 8,
    concurrency: int = 4,
    attempts: int = 2,
) -> Summary:
    require_consistent_arguments(group_size, concurrency)
    identity = None if isinstance(source, Document | ParsedDocument) else document_id
    pieces = await chunk(ctx, source, size=chunk_size, overlap=overlap, document_id=identity)
    if not pieces:
        raise ValueError(f"{MODULE}: source: has no text to summarize")
    whole = maximum_length if len(pieces) == 1 else None
    parts = tuple(
        await ctx.parallel(
            *(
                generate(
                    ctx, model, PART_PROMPT, piece.text, maximum_length=whole, attempts=attempts
                )
                for piece in pieces
            ),
            limit=concurrency,
        )
    )
    texts, rounds = list(parts), 0
    while len(texts) > 1:
        rounds += 1
        last = maximum_length if len(texts) <= group_size else None
        texts = await ctx.parallel(
            *(
                generate(ctx, model, COMBINE_PROMPT, group, maximum_length=last, attempts=attempts)
                for group in groups_of(texts, group_size)
            ),
            limit=concurrency,
        )
    ctx.annotate("parts", "one" if len(parts) == 1 else "many")
    return Summary(texts[0], parts, pieces, rounds)
