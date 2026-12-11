from fractions import Fraction

import pytest

from block_fakes import running
from motif.agent.blocks import ranking
from motif.agent.blocks.ranking.service import fuse_by_reciprocal_rank
from motif.agent.blocks.repository.search import Document


def doc(identifier: str, score: float | None = None) -> Document:
    return Document(identifier, f"text {identifier}", score, {"source": identifier})


def ids(documents: tuple[Document, ...]) -> list[str]:
    return [document.id for document in documents]


def test_rrf_sums_reciprocal_ranks_across_lists() -> None:
    fused = fuse_by_reciprocal_rank([[doc("a"), doc("b"), doc("c")], [doc("c"), doc("a")]], k=60)
    assert ids(fused) == ["a", "c", "b"]
    scores = {document.id: document.score for document in fused}
    assert scores["a"] == float(Fraction(1, 61) + Fraction(1, 62))
    assert scores["c"] == float(Fraction(1, 63) + Fraction(1, 61))
    assert scores["b"] == float(Fraction(1, 62))


def test_rrf_ties_keep_first_seen_order() -> None:
    fused = fuse_by_reciprocal_rank([[doc("x"), doc("y")], [doc("y"), doc("x")]], k=1)
    assert ids(fused) == ["x", "y"]
    assert fused[0].score == fused[1].score == float(Fraction(5, 6))


def test_rrf_counts_a_duplicate_only_at_its_best_rank_within_a_list() -> None:
    fused = fuse_by_reciprocal_rank([[doc("a"), doc("a"), doc("b")]], k=1)
    assert ids(fused) == ["a", "b"]
    assert fused[0].score == 1 / 2
    assert fused[1].score == 1 / 4


def test_rrf_keeps_the_first_seen_copy_of_a_document() -> None:
    first = Document("a", "first text", 0.1, {"from": "bm25"})
    second = Document("a", "second text", 0.9, {"from": "vector"})
    (fused,) = fuse_by_reciprocal_rank([[first], [second]], k=60)
    assert (fused.text, fused.metadata) == ("first text", {"from": "bm25"})
    assert fused.score == 2 / 61


def test_rrf_of_nothing_is_empty() -> None:
    assert fuse_by_reciprocal_rank([], k=60) == ()
    assert fuse_by_reciprocal_rank([[], []], k=60) == ()


async def test_ranking_merge_block_limits_and_validates() -> None:
    rankings = [[doc("a"), doc("b"), doc("c")], [doc("d"), doc("c")]]
    async with running() as ctx:
        assert ids(await ranking.merge(ctx, rankings)) == ["c", "a", "d", "b"]
        assert ids(await ranking.merge(ctx, rankings, limit=2)) == ["c", "a"]
        assert ids(await ranking.merge(ctx, rankings, limit=10, k=1)) == ["c", "a", "d", "b"]
        assert await ranking.merge(ctx, []) == ()
        with pytest.raises(ValueError, match="k: must be at least 1"):
            await ranking.merge(ctx, rankings, k=0)
        with pytest.raises(ValueError, match="limit: must be at least 1"):
            await ranking.merge(ctx, rankings, limit=0)


async def test_ranking_merge_weights_let_one_ranking_count_more() -> None:
    keyword = (doc("a"), doc("b"))
    vector = (doc("b"), doc("a"))
    async with running() as ctx:
        even = await ranking.merge(ctx, [keyword, vector], k=1)
        favour_vector = await ranking.merge(ctx, [keyword, vector], k=1, weights=[0.3, 0.7])
        only_keyword = await ranking.merge(ctx, [keyword, vector], k=1, weights=[1, 0])
    assert ids(even) == ["a", "b"]
    assert ids(favour_vector) == ["b", "a"]
    assert favour_vector[0].score == float(Fraction(0.7) / 2 + Fraction(0.3) / 3)
    assert ids(only_keyword) == ["a", "b"] and only_keyword[1].score == float(Fraction(1, 3))


@pytest.mark.parametrize(
    ("weights", "message"),
    [
        ([1.0], "give one weight per ranking"),
        ([1.0, -0.1], "finite non-negative"),
        ([1.0, float("nan")], "finite non-negative"),
        ([1.0, True], "finite non-negative"),
    ],
)
async def test_ranking_merge_refuses_unusable_weights(weights: list[float], message: str) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await ranking.merge(ctx, [(doc("a"),), (doc("b"),)], weights=weights)
        with pytest.raises(ValueError, match="every item must be a Document"):
            await ranking.merge(ctx, [[{"id": "a"}]])  # type: ignore[list-item]
