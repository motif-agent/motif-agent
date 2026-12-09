from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.repository.search import (
    Document,
    SearchProvider,
    SearchRequest,
    search_documents,
)
from motif.agent.blocks.retrieve.service import scoring_at_least
from motif.agent.core.checks import require_count
from motif.agent.sdk import Context, block

MODULE = "blocks/retrieve/block.py"


@block(role="retrieve", description="Search and keep results above a threshold")
async def retrieve(
    ctx: Context,
    query: str,
    *,
    source: SearchProvider,
    limit: int = 5,
    minimum_score: float | None = None,
    parameters: Mapping[str, Any] | None = None,
) -> tuple[Document, ...]:
    if not query.strip():
        raise ValueError(f"{MODULE}: query: must not be empty")
    require_count("blocks/retrieve/block.py", "limit", limit, at_least=1)
    found = await search_documents(ctx, source, SearchRequest(query, limit, parameters or {}))
    if minimum_score is not None:
        found = scoring_at_least(found, minimum_score)
    return found[:limit]
