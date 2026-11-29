from collections.abc import Sequence

from motif.agent.blocks.merge_ranked.service import fuse_by_reciprocal_rank
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk import Context, block


@block(role="merge_ranked", description="Merge several ranked lists (RRF)")
async def merge_ranked(
    ctx: Context,
    rankings: Sequence[Sequence[Document]],
    *,
    limit: int | None = None,
    k: int = 60,
) -> tuple[Document, ...]:
    if k < 1:
        raise ValueError("blocks/merge_ranked/block.py: k: must be at least 1")
    if limit is not None and limit < 1:
        raise ValueError("blocks/merge_ranked/block.py: limit: must be at least 1")
    return fuse_by_reciprocal_rank(rankings, k)[:limit]
