import random
from functools import partial

import pytest

from block_fakes import EventLog, running
from motif.agent.blocks import context
from motif.agent.blocks.context import (
    Dropped,
    Packed,
)
from motif.agent.blocks.context.service import packed
from motif.agent.blocks.repository.search import Document
from motif.agent.sdk.testing import GROWTH, LINEAR_LIMIT, size_growth

RANKED = (
    Document("a", "환불은 7일 이내", 0.9),
    Document("b", "교환은 고객센터", 0.8),
    Document("a", "같은 id 다른 본문", 0.7),
    Document("c", "환불은  7일\n이내", 0.6),
    Document("d", "배송은 2~3일 걸립니다. 지역에 따라 다릅니다.", 0.5),
    Document("e", "짧음", 0.4),
)


async def test_context_pack_keeps_rank_order_within_the_budget_and_says_why_others_left() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        result = await context.pack(ctx, RANKED, budget=24)
    assert [document.id for document in result.documents] == ["a", "b", "e"]
    assert result.documents[0] is RANKED[0]
    assert result.dropped == (
        Dropped("a", "duplicate"),
        Dropped("c", "duplicate"),
        Dropped("d", "over_budget"),
    )
    assert (result.used, result.remaining) == (len("환불은 7일 이내") + 8 + 2, 5)
    assert log.block_annotations() == [{"role": "context.pack", "budget": "exhausted"}]


async def test_context_pack_counts_with_a_custom_measure_and_overhead() -> None:
    words: list[str] = []

    def by_words(text: str) -> int:
        words.append(text)
        return len(text.split())

    async with running() as ctx:
        result = await context.pack(
            ctx, RANKED, budget=8, measure=by_words, per_document=1, limit=2
        )
    assert [document.id for document in result.documents] == ["a", "b"]
    assert result.used == 3 + 1 + 2 + 1
    assert [item.reason for item in result.dropped] == [
        "duplicate",
        "duplicate",
        "over_limit",
        "over_limit",
    ]
    assert len(words) == 2


async def test_context_pack_of_nothing_is_empty_and_not_annotated() -> None:
    log = EventLog()
    async with running(log=log) as ctx:
        result = await context.pack(ctx, (), budget=10)
    assert result == Packed((), (), 0, 10)
    assert log.block_annotations() == [{"role": "context.pack"}]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"budget": 0}, "budget: must be at least 1"),
        ({"budget": True}, "budget: must be at least 1"),
        ({"budget": 5, "per_document": -1}, "per_document: must not be negative"),
        ({"budget": 5, "limit": 0}, "limit: must be at least 1"),
        ({"budget": 5, "measure": lambda text: -1}, "measure: must return a non-negative int"),
        ({"budget": 5, "measure": lambda text: 1.5}, "measure: must return a non-negative int"),
    ],
)
async def test_context_pack_refuses_inconsistent_arguments(
    arguments: dict[str, object], message: str
) -> None:
    async with running() as ctx:
        with pytest.raises(ValueError, match=message):
            await context.pack(ctx, RANKED, **arguments)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="every item must be a Document"):
            await context.pack(ctx, [{"id": "a", "text": "x"}], budget=5)  # type: ignore[list-item]


@pytest.mark.parametrize("seed", range(30))
def test_context_pack_never_exceeds_the_budget_and_accounts_for_every_document(seed: int) -> None:
    generator = random.Random(seed)
    documents = [
        Document(f"d{generator.randrange(20)}", "x" * generator.randrange(0, 30))
        for _ in range(generator.randrange(0, 40))
    ]
    budget = generator.randrange(1, 200)
    result = packed(documents, budget, len, generator.randrange(0, 5), limit=None)
    assert result.used <= budget
    assert len(result.documents) + len(result.dropped) == len(documents)
    kept = [document.id for document in result.documents]
    assert len(kept) == len(set(kept))
    identities = {id(document) for document in result.documents}
    assert kept == [document.id for document in documents if id(document) in identities]


def test_context_pack_scales_to_many_candidates() -> None:
    documents = [Document(f"d{n}", f"문서 {n} 본문 " * 20) for n in range(20_000)]
    result = packed(documents, 100_000, len, 0, limit=None)
    assert result.documents and result.used <= 100_000
    each = len(documents) // GROWTH
    assert (
        size_growth(
            lambda times: partial(packed, documents[: each * times], 100_000, len, 0, limit=None)
        )
        < LINEAR_LIMIT
    )
