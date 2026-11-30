import math
from collections.abc import Sequence
from fractions import Fraction

from motif.agent.blocks.merge_ranked.service import fuse_by_reciprocal_rank
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context, block


def exact_weights(
    weights: Sequence[float] | None, rankings: Sequence[Sequence[Document]]
) -> list[Fraction] | None:
    if weights is None:
        return None
    if len(weights) != len(rankings):
        raise ValueError("blocks/merge_ranked/block.py: weights: give one weight per ranking")
    for weight in weights:
        if (
            isinstance(weight, bool)
            or not isinstance(weight, int | float)
            or not math.isfinite(weight)
            or weight < 0
        ):
            raise ValueError(
                "blocks/merge_ranked/block.py: weights: must be finite non-negative numbers"
            )
    return [Fraction(weight) for weight in weights]


@block(role="merge_ranked", description="Merge several ranked lists (RRF)")
async def merge_ranked(
    ctx: Context,
    rankings: Sequence[Sequence[Document]],
    *,
    limit: int | None = None,
    k: int = 60,
    weights: Sequence[float] | None = None,
) -> tuple[Document, ...]:
    if k < 1:
        raise ValueError("blocks/merge_ranked/block.py: k: must be at least 1")
    if limit is not None and limit < 1:
        raise ValueError("blocks/merge_ranked/block.py: limit: must be at least 1")
    if not all(isinstance(document, Document) for ranking in rankings for document in ranking):
        raise ValueError("blocks/merge_ranked/block.py: rankings: every item must be a Document")
    return fuse_by_reciprocal_rank(rankings, k, exact_weights(weights, rankings))[:limit]
