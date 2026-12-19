from collections.abc import Sequence

from tystio.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    object_schema,
    read_within_attempts,
    require_attempts,
)
from tystio.agent.blocks.repository.search import Document
from tystio.agent.blocks.rerank.provider import (
    RerankProvider,
    RerankRequest,
    rank_documents,
    ranking_payload,
)
from tystio.agent.blocks.rerank.service import (
    RERANK_PROMPT,
    RerankResponseInvalid,
    ranked_documents,
    valid_documents,
)
from tystio.agent.sdk import Context, block

MODULE = "blocks/rerank/block.py"


def scores_schema(documents: Sequence[Document]) -> dict[str, object]:
    scores = object_schema(
        {document.id: {"type": "number"} for document in documents},
        [document.id for document in documents],
    )
    return object_schema({"scores": {**scores, "additionalProperties": False}}, ["scores"])


@block(role="rerank", description="Reorder search results by relevance to the query")
async def rerank(
    ctx: Context,
    query: str,
    documents: Sequence[Document],
    *,
    provider: ModelProvider | RerankProvider,
    limit: int = 5,
    prompt: str | None = None,
    attempts: int = 1,
) -> tuple[Document, ...]:
    """``prompt`` and ``attempts`` apply only when the provider is a ModelProvider."""
    valid_documents(query, documents, limit)
    require_attempts(attempts, MODULE)
    if not documents:
        return ()
    if isinstance(provider, ModelProvider):
        request = ModelRequest(
            prompt or RERANK_PROMPT,
            ranking_payload(query, documents),
            {"task": "rerank"},
            scores_schema(documents),
        )
        return await read_within_attempts(
            ctx,
            provider,
            request,
            lambda response: ranked_documents(documents, response, limit),
            rejections=(RerankResponseInvalid,),
            attempts=attempts,
        )
    response = await rank_documents(ctx, provider, RerankRequest(query, tuple(documents)))
    return ranked_documents(documents, response, limit)
