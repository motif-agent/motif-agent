from collections.abc import Mapping
from typing import Any, cast

import pytest

from block_fakes import running
from motif.agent.blocks.repository.search import (
    Document,
    SearchProvider,
    SearchRequest,
    SearchResponseInvalid,
)
from motif.agent.blocks.retrieve import retrieve
from motif.agent.core.mediation.kernel import MediationDenied

FOUND = [
    {"id": "d1", "text": "alpha", "score": 0.9, "metadata": {"page": 1}},
    {"id": "d2", "text": "beta", "score": 0.4},
    {"id": "d3", "text": "gamma"},
    {"id": "d4", "text": "delta", "score": 2},
]


class Index:
    def __init__(self, response: Any = None) -> None:
        self.response = {"documents": FOUND} if response is None else response
        self.requests: list[SearchRequest] = []

    async def search(self, request: SearchRequest) -> Mapping[str, Any]:
        self.requests.append(request)
        return cast(Mapping[str, Any], self.response)

    def provider(self, name: str = "index") -> SearchProvider:
        return SearchProvider(name, self.search)


async def test_retrieve_returns_documents_and_forwards_the_request() -> None:
    index = Index()
    source = index.provider()
    async with running(source) as ctx:
        found = await retrieve(ctx, "what is alpha", source=source, limit=3, parameters={"k": 1})
    assert [document.id for document in found] == ["d1", "d2", "d3"]
    assert found[0] == Document("d1", "alpha", 0.9, {"page": 1})
    assert found[2].score is None and found[2].metadata == {}
    assert index.requests == [SearchRequest("what is alpha", 3, {"k": 1})]


async def test_retrieve_keeps_only_scored_documents_above_the_threshold() -> None:
    index = Index()
    source = index.provider()
    async with running(source) as ctx:
        found = await retrieve(ctx, "q", source=source, minimum_score=0.5)
        everything = await retrieve(ctx, "q", source=source, minimum_score=0.4, limit=2)
    assert [document.id for document in found] == ["d1", "d4"]
    assert found[1].score == 2.0
    assert [document.id for document in everything] == ["d1", "d2"]
    assert index.requests[0] == SearchRequest("q", 5, {})


async def test_retrieve_validates_its_arguments_before_searching() -> None:
    index = Index()
    source = index.provider()
    async with running(source) as ctx:
        with pytest.raises(ValueError, match="query: must be a non-empty string"):
            await retrieve(ctx, "   ", source=source)
        with pytest.raises(ValueError, match="limit: must be at least 1"):
            await retrieve(ctx, "q", source=source, limit=0)
    assert index.requests == []


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ("documents", "must be a JSON object"),
        ({}, "documents: must be a list"),
        ({"documents": {"id": "x"}}, "documents: must be a list"),
        ({"documents": ["d1"]}, "every entry must be a JSON object"),
        ({"documents": [{"id": "", "text": "x"}]}, "id: must be a non-empty string"),
        ({"documents": [{"id": 3, "text": "x"}]}, "id: must be a non-empty string"),
        ({"documents": [{"id": "x", "text": None}]}, "text: must be a string"),
        ({"documents": [{"id": "x", "text": "t", "score": "high"}]}, "score: must be a number"),
        ({"documents": [{"id": "x", "text": "t", "score": True}]}, "score: must be a number"),
        ({"documents": [{"id": "x", "text": "t", "metadata": []}]}, "metadata: must be a JSON"),
        (
            {"documents": [{"id": "x", "text": "first"}, {"id": "x", "text": "second"}]},
            "id: 'x' appears more than once",
        ),
    ],
)
async def test_retrieve_refuses_a_malformed_search_response(response: Any, message: str) -> None:
    source = Index(response).provider()
    async with running(source) as ctx:
        with pytest.raises(SearchResponseInvalid, match=message):
            await retrieve(ctx, "q", source=source)


async def test_retrieve_from_an_unregistered_source_is_denied() -> None:
    index = Index()
    async with running() as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await retrieve(ctx, "q", source=index.provider("elsewhere"))
    assert index.requests == []


def test_search_provider_needs_a_name() -> None:
    with pytest.raises(
        ValueError, match="blocks/repository/search.py: name: must be a non-empty string"
    ):
        SearchProvider("", Index().search)
