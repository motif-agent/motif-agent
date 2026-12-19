from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.repository.model import ModelProvider, ModelRequest
from tystio.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from waiting import park

FAQ = (
    Document("refund", "Unused items can be refunded within 14 days of delivery."),
    Document("shipping", "Orders ship within 2 business days from the warehouse."),
    Document("exchange", "Items can be exchanged once within 30 days of delivery."),
)


def failing_source(name: str, error: BaseException) -> SearchProvider:
    async def search(request: SearchRequest) -> Mapping[str, Any]:
        raise error

    return SearchProvider(name, search)


def slow_source(name: str) -> SearchProvider:
    async def search(request: SearchRequest) -> Mapping[str, Any]:
        await park()
        return {"documents": []}

    return SearchProvider(name, search)


def fixed_source(name: str, *documents: Document) -> SearchProvider:
    async def search(request: SearchRequest) -> list[Document]:
        return list(documents[: request.limit])

    return SearchProvider(name, search)


def quoting_model(name: str = "writer", *, quote: str | None = None) -> ModelProvider:

    async def complete(request: ModelRequest) -> Mapping[str, Any]:
        shown = request.input["documents"]
        if not shown:
            return {"text": None, "claims": []}
        first = shown[0]
        cited = quote if quote is not None else first["text"].split(".")[0]
        return {
            "text": cited,
            "claims": [
                {"text": cited, "citations": [{"evidence_id": first["id"], "quote": cited}]}
            ],
        }

    return ModelProvider(name, complete)
