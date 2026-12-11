import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol, Self, SupportsFloat

from motif.agent.blocks.common import object_response
from motif.agent.blocks.repository.provider import JsonProvider
from motif.agent.blocks.repository.search import Document
from motif.agent.blocks.rerank.service import RerankResponseInvalid, ranked_documents
from motif.agent.sdk import Context, OperationKind

MODULE = "blocks/rerank/provider.py"

RERANK_ACTION = "rerank"
type Ranking = Callable[["RerankRequest"], Awaitable[Mapping[str, Any]]]


@dataclass(frozen=True)
class RerankRequest:
    query: str
    documents: tuple[Document, ...]


class Encoder(Protocol):
    def predict(self, pairs: list[tuple[str, str]], /) -> Iterable[SupportsFloat]: ...


@dataclass(frozen=True)
class RerankProvider(JsonProvider):
    name: str
    rank: Ranking
    module: ClassVar[str] = MODULE
    kind: ClassVar[OperationKind] = OperationKind.INVOKE
    action: ClassVar[str] = RERANK_ACTION

    async def respond(self, payload: Any) -> Any:
        return await self.rank(
            RerankRequest(
                payload["query"],
                tuple(Document(item["id"], item["text"]) for item in payload["documents"]),
            )
        )

    async def probe(self, request: RerankRequest) -> tuple[Document, ...]:
        response = await self.answer_as_runtime(ranking_payload(request.query, request.documents))
        return ranked_documents(
            request.documents,
            object_response(response, RerankResponseInvalid, self.module),
            len(request.documents),
        )

    @classmethod
    def cross_encoder(cls, name: str, encoder: Encoder) -> Self:
        """Score query-document pairs with a cross-encoder in a thread."""

        async def rank(request: RerankRequest) -> Mapping[str, Any]:
            pairs = [(request.query, document.text) for document in request.documents]
            predicted = list(await asyncio.to_thread(encoder.predict, pairs))
            if len(predicted) != len(pairs):
                raise RerankResponseInvalid(
                    f"{MODULE}: predict: gave {len(predicted)} scores for {len(pairs)} documents"
                )
            scores = {
                document.id: float(score)
                for document, score in zip(request.documents, predicted, strict=True)
            }
            return {"scores": scores}

        return cls(name, rank)


def ranking_payload(query: str, documents: Sequence[Document]) -> dict[str, Any]:
    return {
        "query": query,
        "documents": [{"id": document.id, "text": document.text} for document in documents],
    }


async def rank_documents(
    ctx: Context, provider: RerankProvider, request: RerankRequest
) -> Mapping[str, Any]:
    response = await ctx.invoke(
        OperationKind.INVOKE,
        provider.name,
        RERANK_ACTION,
        ranking_payload(request.query, request.documents),
    )
    return object_response(response, RerankResponseInvalid, MODULE)
