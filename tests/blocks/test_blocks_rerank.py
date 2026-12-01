from collections.abc import Mapping
from typing import Any, SupportsFloat, cast

import pytest

from block_fakes import plain, running, scripted
from motif.agent.blocks.repository.model import ModelRequest, ModelResponseInvalid
from motif.agent.blocks.repository.search import Document
from motif.agent.blocks.rerank import (
    RerankProvider,
    RerankRequest,
    RerankResponseInvalid,
    cross_encoder_provider,
    rerank,
)
from motif.agent.blocks.rerank.block import DEFAULT_PROMPT
from motif.agent.core.mediation.kernel import MediationDenied

DOCUMENTS = (
    Document("a", "apples", 0.1, {"src": "bm25"}),
    Document("b", "bananas", 0.2),
    Document("c", "cherries", 0.3),
)


class Ranker:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.requests: list[RerankRequest] = []

    async def rank(self, request: RerankRequest) -> Mapping[str, Any]:
        self.requests.append(request)
        return cast(Mapping[str, Any], self.response)


def ids(documents: tuple[Document, ...]) -> list[str]:
    return [document.id for document in documents]


async def test_rerank_with_a_model_orders_by_score_and_replaces_scores() -> None:
    model = scripted({"scores": {"a": 0.2, "b": 0.9, "c": 0.5}})
    async with running(model.provider) as ctx:
        ranked = await rerank(ctx, "fruit", DOCUMENTS, provider=model.provider, limit=2)
    assert ids(ranked) == ["b", "c"]
    assert [document.score for document in ranked] == [0.9, 0.5]
    assert plain(model.requests) == [
        ModelRequest(
            DEFAULT_PROMPT,
            {
                "query": "fruit",
                "documents": [
                    {"id": "a", "text": "apples"},
                    {"id": "b", "text": "bananas"},
                    {"id": "c", "text": "cherries"},
                ],
            },
            {"task": "rerank"},
        )
    ]


async def test_rerank_with_a_rerank_provider_keeps_metadata_and_ties_in_input_order() -> None:
    ranker = Ranker({"scores": {"a": 1, "b": 1, "c": 2}})
    provider = RerankProvider("ranker", ranker.rank)
    async with running(provider) as ctx:
        ranked = await rerank(ctx, "fruit", DOCUMENTS, provider=provider, prompt="unused")
    assert ids(ranked) == ["c", "a", "b"]
    assert ranked[1].metadata == {"src": "bm25"}
    assert ranker.requests == [
        RerankRequest(
            "fruit", (Document("a", "apples"), Document("b", "bananas"), Document("c", "cherries"))
        )
    ]


async def test_rerank_of_no_documents_makes_no_call() -> None:
    model = scripted({"scores": {}})
    async with running(model.provider) as ctx:
        assert await rerank(ctx, "fruit", [], provider=model.provider) == ()
    assert model.calls == 0


class Encoder:
    def __init__(self, scores: list[float]) -> None:
        self.scores = scores
        self.pairs: list[tuple[str, str]] = []

    def predict(self, pairs: list[tuple[str, str]], /) -> list[SupportsFloat]:
        self.pairs.extend(pairs)
        return list(self.scores)


async def test_cross_encoder_provider_scores_query_document_pairs() -> None:
    encoder = Encoder([0.1, 0.7, 0.4])
    provider = cross_encoder_provider("cross", encoder)
    async with running(provider) as ctx:
        ranked = await rerank(ctx, "fruit", DOCUMENTS, provider=provider, limit=3)
    assert ids(ranked) == ["b", "c", "a"]
    assert encoder.pairs == [("fruit", "apples"), ("fruit", "bananas"), ("fruit", "cherries")]


async def test_cross_encoder_provider_refuses_a_short_prediction() -> None:
    provider = cross_encoder_provider("cross", Encoder([0.1]))
    async with running(provider) as ctx:
        with pytest.raises(ValueError):
            await rerank(ctx, "fruit", DOCUMENTS, provider=provider)


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"scores": [0.1, 0.2, 0.3]},
        {"scores": {"a": 0.1, "b": 0.2}},
        {"scores": {"a": 0.1, "b": 0.2, "c": 0.3, "d": 0.4}},
        {"scores": {"a": 0.1, "b": 0.2, "c": "high"}},
        {"scores": {"a": 0.1, "b": 0.2, "c": True}},
        {"scores": {"a": 0.1, "b": 0.2, "c": None}},
    ],
)
async def test_rerank_refuses_a_response_that_does_not_score_exactly_the_inputs(
    response: Any,
) -> None:
    model = scripted(response)
    ranker = Ranker(response)
    provider = RerankProvider("ranker", ranker.rank)
    async with running(model.provider, provider) as ctx:
        with pytest.raises(RerankResponseInvalid):
            await rerank(ctx, "fruit", DOCUMENTS, provider=model.provider)
        with pytest.raises(RerankResponseInvalid):
            await rerank(ctx, "fruit", DOCUMENTS, provider=provider)


async def test_rerank_refuses_non_object_responses() -> None:
    model = scripted(["a"])
    provider = RerankProvider("ranker", Ranker(["a"]).rank)
    async with running(model.provider, provider) as ctx:
        with pytest.raises(ModelResponseInvalid):
            await rerank(ctx, "fruit", DOCUMENTS, provider=model.provider)
        with pytest.raises(RerankResponseInvalid, match="must be a JSON object"):
            await rerank(ctx, "fruit", DOCUMENTS, provider=provider)


@pytest.mark.parametrize(
    ("query", "documents", "limit", "message"),
    [
        ("  ", DOCUMENTS, 5, "query: must be 1 to 4096 characters"),
        ("q" * 4097, DOCUMENTS, 5, "query: must be 1 to 4096 characters"),
        ("q", DOCUMENTS, 0, "limit: must be at least 1"),
        ("q", [Document(str(n), "t") for n in range(101)], 5, "at most 100 documents"),
        ("q", [Document("", "t")], 5, "invalid document"),
        ("q", [Document("x" * 257, "t")], 5, "invalid document"),
        ("q", [Document("x", "t" * 32769)], 5, "invalid document"),
        ("q", [{"id": "x", "text": "t"}], 5, "invalid document"),
        ("q", [Document("x", "t"), Document("x", "u")], 5, "duplicate identifiers"),
    ],
)
async def test_rerank_validates_its_inputs_before_calling(
    query: Any, documents: Any, limit: int, message: str
) -> None:
    model = scripted({"scores": {}})
    async with running(model.provider) as ctx:
        with pytest.raises(ValueError, match=message):
            await rerank(ctx, query, documents, provider=model.provider, limit=limit)
    assert model.calls == 0


async def test_rerank_with_an_unregistered_provider_is_denied() -> None:
    ranker = Ranker({"scores": {}})
    async with running() as ctx:
        with pytest.raises(MediationDenied):
            await rerank(ctx, "q", DOCUMENTS, provider=RerankProvider("ranker", ranker.rank))
    assert ranker.requests == []
