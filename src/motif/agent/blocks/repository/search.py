from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from motif.agent.blocks.common import object_response
from motif.agent.blocks.repository.provider import JsonProvider
from motif.agent.sdk import Context, OperationKind, SdkError

SEARCH_ACTION = "search"


class SearchResponseInvalid(SdkError): ...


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


Search = Callable[[SearchRequest], Awaitable[Mapping[str, Any]]]


@dataclass(frozen=True)
class SearchProvider(JsonProvider):
    name: str
    search: Search
    module: ClassVar[str] = "blocks/repository/search.py"
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = SEARCH_ACTION

    async def respond(self, payload: Any) -> Any:
        return await self.search(
            SearchRequest(payload["query"], payload["limit"], payload["parameters"])
        )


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
    if score is not None and (isinstance(score, bool) or not isinstance(score, int | float)):
        raise SearchResponseInvalid("blocks/repository/search.py: score: must be a number")
    if not isinstance(metadata, dict):
        raise SearchResponseInvalid("blocks/repository/search.py: metadata: must be a JSON object")
    return Document(identifier, text, None if score is None else float(score), metadata)


async def search_documents(
    ctx: Context, provider: SearchProvider, request: SearchRequest
) -> tuple[Document, ...]:
    payload = {
        "query": request.query,
        "limit": request.limit,
        "parameters": dict(request.parameters),
    }
    response = await ctx.invoke(OperationKind.INVOKE, provider.name, SEARCH_ACTION, payload)
    response = object_response(response, SearchResponseInvalid, "blocks/repository/search.py")
    entries = response.get("documents")
    if not isinstance(entries, list):
        raise SearchResponseInvalid("blocks/repository/search.py: documents: must be a list")
    return tuple(document_from(entry) for entry in entries)
