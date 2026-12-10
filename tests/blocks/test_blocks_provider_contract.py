import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import pytest

from block_fakes import running
from motif.agent.blocks.classify import Label, classify
from motif.agent.blocks.document import (
    ParsedDocument,
    ParsedPage,
    ParseRequest,
    ParseResponseInvalid,
    ParserProvider,
)
from motif.agent.blocks.repository.master import (
    MasterProvider,
    MasterQuery,
    MasterRecord,
    MasterResponseInvalid,
)
from motif.agent.blocks.repository.model import (
    ModelProvider,
    ModelRequest,
    ModelResponseInvalid,
    embedding_model,
)
from motif.agent.blocks.repository.provider import ResponseInvalid
from motif.agent.blocks.repository.search import (
    Document,
    SearchProvider,
    SearchRequest,
    SearchResponseInvalid,
)
from motif.agent.blocks.repository.sql import Rows, SqlProvider, SqlQuery, SqlResponseInvalid
from motif.agent.blocks.rerank import RerankProvider, RerankRequest, RerankResponseInvalid

type Answer = Callable[[Any], Awaitable[Any]]


def answering(response: Any) -> Answer:
    async def answer(request: Any) -> Any:
        return response

    return answer


SEARCH = SearchRequest("refund", 2, {"tenant": "a"})
MASTER = MasterQuery("drug", "tylenol")
SQL = SqlQuery("SELECT 1", 2)
RERANK = RerankRequest("refund", (Document("a", "x"), Document("b", "y")))
PARSE = ParseRequest(b"%PDF-1.7", "application/pdf")


@pytest.mark.parametrize(
    "error",
    [
        ModelResponseInvalid,
        SearchResponseInvalid,
        MasterResponseInvalid,
        SqlResponseInvalid,
        RerankResponseInvalid,
        ParseResponseInvalid,
    ],
)
def test_every_provider_response_error_shares_one_base(error: type[Exception]) -> None:
    assert issubclass(error, ResponseInvalid)


async def test_probes_return_what_the_blocks_would_read() -> None:
    search = SearchProvider(
        "search", answering({"documents": [{"id": "a", "text": "x", "score": 1}]})
    )
    master = MasterProvider("master", answering({"records": [{"code": "D1", "name": "T"}]}))
    sql = SqlProvider("sql", answering({"columns": ["n"], "rows": [[1]]}))
    rerank = RerankProvider("rerank", answering({"scores": {"a": 0.1, "b": 0.9}}))
    parser = ParserProvider("parser", answering({"pages": [{"number": 1, "text": "p"}]}))
    model = ModelProvider("model", answering({"label": "x"}))

    assert await search.probe(SEARCH) == (Document("a", "x", 1.0),)
    assert await master.probe(MASTER) == (MasterRecord("D1", "T"),)
    assert await sql.probe(SQL) == Rows(("n",), ((1,),))
    assert [document.id for document in await rerank.probe(RERANK)] == ["b", "a"]
    parsed = await parser.probe(PARSE)
    assert isinstance(parsed, ParsedDocument) and parsed.pages == (ParsedPage(1, "p"),)
    assert await model.probe(ModelRequest("i", "x")) == {"label": "x"}


@pytest.mark.parametrize(
    ("make", "request_value", "error"),
    [
        (SearchProvider, SEARCH, SearchResponseInvalid),
        (MasterProvider, MASTER, MasterResponseInvalid),
        (SqlProvider, SQL, SqlResponseInvalid),
        (RerankProvider, RERANK, RerankResponseInvalid),
        (ParserProvider, PARSE, ParseResponseInvalid),
        (ModelProvider, ModelRequest("i", "x"), ModelResponseInvalid),
    ],
)
async def test_probes_reject_a_response_that_breaks_the_contract(
    make: Callable[[str, Answer], Any], request_value: Any, error: type[Exception]
) -> None:
    provider = make("p", answering(["not", "an", "object"]))
    with pytest.raises(error):
        await provider.probe(request_value)


@pytest.mark.parametrize(
    "response",
    [
        {"documents": [{"id": "a", "text": math.nan}]},
        {1: object()},
        {"documents": [], 1: "x"},
        {"documents": [{"id": "a", "text": "t", "metadata": {2: "x", "2": "y"}}]},
    ],
)
async def test_probes_reject_a_response_the_runtime_could_not_carry(response: Any) -> None:
    provider = SearchProvider("search", answering(response))
    with pytest.raises(ResponseInvalid, match="response: must be a JSON value"):
        await provider.probe(SEARCH)


async def test_probe_hands_the_provider_the_request_the_runtime_would_send() -> None:
    seen: list[SearchRequest] = []

    async def search(request: SearchRequest) -> Mapping[str, Any]:
        seen.append(request)
        return {"documents": []}

    await SearchProvider("search", search).probe(SearchRequest("q", 3, {"filters": ("a", "b")}))
    assert seen == [SearchRequest("q", 3, {"filters": ["a", "b"]})]


async def test_embedding_model_hides_the_embedding_task_from_the_author() -> None:
    asked: list[tuple[str, ...]] = []

    async def embed(texts: tuple[str, ...]) -> Sequence[Sequence[float]]:
        asked.append(texts)
        return [(0.6, 0.8) for _ in texts]

    embedder = embedding_model("embedder", embed)
    vectors = {"delivery": [[0.6, 0.8]], "refund": [[1.0, 0.0]]}
    labels = (Label("delivery"), Label("refund"))
    async with running(embedder) as ctx:
        chosen = await classify(
            ctx, "where is it", labels, embedder=embedder, label_vectors=vectors
        )
    assert chosen.label == "delivery" and chosen.decided_by == "embedding"
    assert asked == [("where is it",)]


async def test_embedding_model_refuses_to_answer_as_a_chat_model() -> None:
    async def embed(texts: tuple[str, ...]) -> Sequence[Sequence[float]]:
        raise AssertionError("must not embed a chat request")

    embedder = embedding_model("embedder", embed)
    with pytest.raises(ValueError, match="answers only embedding requests"):
        await embedder.probe(ModelRequest("classify", "text", {"labels": []}))
