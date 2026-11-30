from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.common import float_of, object_response
from motif.agent.blocks.repository.provider import JsonProvider, ResponseInvalid
from motif.agent.blocks.values import json_value
from motif.agent.sdk import Context, OperationKind

SEARCH_ACTION = "search"


class SearchResponseInvalid(ResponseInvalid): ...


@dataclass(frozen=True)
class SearchRequest:
    query: str
    limit: int
    parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Document:
    id: str
    text: str
    score: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


Search = Callable[[SearchRequest], Awaitable[Mapping[str, Any] | Sequence[Document]]]


@dataclass(frozen=True)
class SearchProvider(JsonProvider):
    name: str
    search: Search
    module: ClassVar[str] = "blocks/repository/search.py"
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = SEARCH_ACTION

    async def respond(self, payload: Any) -> Any:
        found = await self.search(
            SearchRequest(payload["query"], payload["limit"], payload["parameters"])
        )
        if not isinstance(found, list | tuple):
            return found
        return {"documents": json_value(list(found))}

    async def probe(self, request: SearchRequest) -> tuple[Document, ...]:
        return documents_of(await self.answer_as_runtime(search_payload(request)))


def document_from(entry: Any) -> Document:
    if not isinstance(entry, dict):
        raise SearchResponseInvalid(
            "blocks/repository/search.py: documents: every entry must be a JSON object"
        )
    identifier, text = entry.get("id"), entry.get("text")
    score, metadata = entry.get("score"), entry.get("metadata", {})
    if not isinstance(identifier, str) or not identifier:
        raise SearchResponseInvalid("blocks/repository/search.py: id: must be a non-empty string")
    if not isinstance(text, str):
        raise SearchResponseInvalid("blocks/repository/search.py: text: must be a string")
    if score is not None and float_of(score) is None:
        raise SearchResponseInvalid("blocks/repository/search.py: score: must be a number")
    if not isinstance(metadata, dict):
        raise SearchResponseInvalid("blocks/repository/search.py: metadata: must be a JSON object")
    return Document(identifier, text, None if score is None else float(score), metadata)


def search_payload(request: SearchRequest) -> dict[str, Any]:
    return {
        "query": request.query,
        "limit": request.limit,
        "parameters": dict(request.parameters),
    }


def documents_of(response: Any) -> tuple[Document, ...]:
    response = object_response(response, SearchResponseInvalid, "blocks/repository/search.py")
    entries = response.get("documents")
    if not isinstance(entries, list):
        raise SearchResponseInvalid("blocks/repository/search.py: documents: must be a list")
    documents = tuple(document_from(entry) for entry in entries)
    seen: set[str] = set()
    for document in documents:
        if document.id in seen:
            raise SearchResponseInvalid(
                f"blocks/repository/search.py: id: '{document.id}' appears more than once"
            )
        seen.add(document.id)
    return documents


async def search_documents(
    ctx: Context, provider: SearchProvider, request: SearchRequest
) -> tuple[Document, ...]:
    response = await ctx.invoke(
        OperationKind.INVOKE, provider.name, SEARCH_ACTION, search_payload(request)
    )
    return documents_of(response)
