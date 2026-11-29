from collections.abc import Sequence

from motif.agent.blocks.repository.model import ModelProvider, ModelRequest, call_model
from motif.agent.blocks.repository.search import Document
from motif.agent.blocks.rerank.provider import (
    RerankProvider,
    RerankRequest,
    rank_documents,
    ranking_payload,
)
from motif.agent.blocks.rerank.service import ranked_documents, valid_documents
from motif.agent.sdk import Context, block

DEFAULT_PROMPT = (
    "Rank every input document for relevance to the query. "
    "Return a JSON object with 'scores' mapping every original document id "
    "to a finite numerical relevance score. Do not add or omit ids."
)


@block(role="rerank", description="Reorder search results by relevance to the query")
async def rerank(
    ctx: Context,
    query: str,
    documents: Sequence[Document],
    *,
    provider: ModelProvider | RerankProvider,
    limit: int = 5,
    prompt: str = DEFAULT_PROMPT,
) -> tuple[Document, ...]:
    valid_documents(query, documents, limit)
    if not documents:
        return ()
    if isinstance(provider, ModelProvider):
        response = await call_model(
            ctx,
            provider,
            ModelRequest(
                prompt,
                ranking_payload(query, documents),
                {"task": "rerank"},
            ),
        )
    else:
        response = await rank_documents(ctx, provider, RerankRequest(query, tuple(documents)))
    return ranked_documents(documents, response, limit)
