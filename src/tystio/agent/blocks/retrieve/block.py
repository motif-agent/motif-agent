from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.common import MAX_ITEMS, require_bounded_text
from tystio.agent.blocks.repository.search import (
    Document,
    SearchProvider,
    SearchRequest,
    search_documents,
)
from tystio.agent.blocks.retrieve.service import scoring_at_least
from tystio.agent.kernel.checks import require_count, require_nonempty_text
from tystio.agent.sdk import Context, block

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
    require_nonempty_text(MODULE, "query", query)
    require_bounded_text(MODULE, "query", query)
    require_count(MODULE, "limit", limit, at_least=1)
    if limit > MAX_ITEMS:
        raise ValueError(f"{MODULE}: limit: must not exceed {MAX_ITEMS}")
    found = await search_documents(ctx, source, SearchRequest(query, limit, parameters or {}))
    if minimum_score is not None:
        found = scoring_at_least(found, minimum_score)
    return found[:limit]
