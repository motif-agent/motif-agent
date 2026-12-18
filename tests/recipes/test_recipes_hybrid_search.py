import asyncio
import math
from collections.abc import Mapping
from typing import Any

import pytest

from block_fakes import EventLog, running, scripted
from domain_blocks import keyword_search
from motif.agent._internal.runtime.runs.offload import WorkAbandoned
from motif.agent._internal.runtime.state_log import StateAppendFailed
from motif.agent.blocks.repository.search import Document, SearchProvider, SearchRequest
from motif.agent.blocks.rerank import RerankProvider, RerankRequest
from motif.agent.kernel.audit import AuditUnavailable
from motif.agent.kernel.digest import UnverifiableValue
from motif.agent.kernel.effects.errors import JournalUnavailable
from motif.agent.kernel.effects.state import EffectState
from motif.agent.kernel.labels import LabelError
from motif.agent.kernel.operation import MediationDenied
from motif.agent.kernel.policy.bundle import BundleRejected, BundleRejection
from motif.agent.recipes.hybrid_search import (
    SearchFailed,
    SearchResults,
    SourceFailure,
    hybrid_search,
)
from motif.agent.sdk import (
    RunNotActive,
    SdkError,
    SecurityConfigurationError,
    ToolOutcomeUnconfirmed,
)
from recipe_fakes import FAQ, failing_source, fixed_source, slow_source
from waiting import park, run_ready_tasks

REFUND, SHIPPING, EXCHANGE = FAQ
TIMEOUT = 60.0


async def test_two_sources_are_fused_so_agreement_ranks_first() -> None:
    keywords = fixed_source("keywords", SHIPPING, REFUND)
    vectors = fixed_source("vectors", REFUND, EXCHANGE)
    async with running(keywords, vectors) as ctx:
        found = await hybrid_search(ctx, "refund", [keywords, vectors], limit=2)
    assert [document.id for document in found.documents] == ["refund", "shipping"]
    assert found.failures == () and not found.partial


async def test_a_single_source_keeps_its_own_order_and_scores() -> None:
    index = keyword_search("index", FAQ)
    async with running(index) as ctx:
        found = await hybrid_search(ctx, "refunded within 14 days", [index], limit=1)
    assert [document.id for document in found.documents] == ["refund"]
    assert found.documents[0].score == 1.0


async def test_a_failing_source_leaves_a_partial_result_that_says_so() -> None:
    index = keyword_search("index", FAQ)
    broken = failing_source("broken", ConnectionError("down"))
    log = EventLog()
    async with running(index, broken, log=log) as ctx:
        found = await hybrid_search(ctx, "refunded", [broken, index], weights=[0.2, 0.8])
    assert found.partial
    assert found.failures == (SourceFailure("broken", "ConnectionError"),)
    assert [document.id for document in found.documents] == ["refund"]
    assert {"role": "hybrid_search", "search": "partial"} in log.block_annotations()


async def test_every_source_failing_raises_with_each_reason() -> None:
    one = failing_source("one", ConnectionError("down"))
    two = failing_source("two", RuntimeError("bug"))
    async with running(one, two) as ctx:
        with pytest.raises(SearchFailed, match=r"one \(ConnectionError\), two \(RuntimeError\)"):
            await hybrid_search(ctx, "refund", [one, two])


async def test_require_all_raises_the_first_failure_itself() -> None:
    index = keyword_search("index", FAQ)
    broken = failing_source("broken", ConnectionError("down"))
    async with running(index, broken) as ctx:
        with pytest.raises(ConnectionError, match="down"):
            await hybrid_search(ctx, "refund", [index, broken], require_all=True)


async def test_a_slow_source_times_out_and_the_rest_still_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop = asyncio.get_running_loop()
    real_time = loop.time
    skipped = 0.0
    monkeypatch.setattr(loop, "time", lambda: real_time() + skipped)
    keywords = keyword_search("index", FAQ)
    answering: list[asyncio.Task[Any]] = []

    async def search_index(request: SearchRequest) -> Any:
        task = asyncio.current_task()
        assert task is not None
        answering.append(task)
        return await keywords.search(request)

    async def stalled(request: SearchRequest) -> Mapping[str, Any]:
        nonlocal skipped
        while not answering:
            await asyncio.sleep(0)
        await asyncio.wait(answering)
        # Why: the timeout passes on the loop clock only after the index has answered, so
        # neither source races the real clock however loaded the machine is.
        skipped += 2 * TIMEOUT
        await park()
        return {"documents": []}

    index, slow = SearchProvider("index", search_index), SearchProvider("slow", stalled)
    async with running(index, slow) as ctx:
        found = await hybrid_search(ctx, "refunded", [slow, index], timeout=TIMEOUT)
    assert found.failures == (SourceFailure("slow", "TimeoutError"),)
    assert found.documents[0].id == "refund"


async def test_an_unregistered_source_is_a_denial_not_a_partial_result() -> None:
    index = keyword_search("index", FAQ)
    unknown = fixed_source("unknown", REFUND)
    async with running(index) as ctx:
        with pytest.raises(MediationDenied, match="unregistered_operation"):
            await hybrid_search(ctx, "refund", [index, unknown])


async def test_cancellation_is_not_swallowed_as_a_source_failure() -> None:
    slow = slow_source("slow")
    index = keyword_search("index", FAQ)
    async with running(slow, index) as ctx:

        async def search() -> SearchResults:
            return await hybrid_search(ctx, "refund", [slow, index])

        task = asyncio.create_task(search())
        await run_ready_tasks()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def scores_by_length(request: RerankRequest) -> Mapping[str, Any]:
    return {"scores": {document.id: -len(document.text) for document in request.documents}}


RERANKER = RerankProvider("rr", scores_by_length)


async def test_a_reranker_reorders_the_fused_candidates() -> None:
    keywords = fixed_source("keywords", REFUND, EXCHANGE, SHIPPING)
    reranker = RerankProvider("reranker", scores_by_length)
    async with running(keywords, reranker) as ctx:
        found = await hybrid_search(ctx, "policy", [keywords], reranker=reranker, limit=2)
    shortest = sorted(FAQ, key=lambda document: len(document.text))[:2]
    assert [document.id for document in found.documents] == [d.id for d in shortest]


async def test_a_failing_reranker_falls_back_to_the_fused_order() -> None:
    keywords = fixed_source("keywords", REFUND, SHIPPING)
    reranker = scripted(ValueError("model offline"), name="reranker")
    async with running(keywords, reranker.provider) as ctx:
        found = await hybrid_search(ctx, "policy", [keywords], reranker=reranker.provider)
    assert [document.id for document in found.documents] == ["refund", "shipping"]
    assert found.failures == (SourceFailure("reranker", "ValueError"),)


async def test_no_candidates_skip_the_reranker() -> None:
    empty = fixed_source("empty")
    reranker = scripted({"scores": {}}, name="reranker")
    async with running(empty, reranker.provider) as ctx:
        found = await hybrid_search(ctx, "policy", [empty], reranker=reranker.provider)
    assert found.documents == () and reranker.calls == 0


async def test_each_source_is_asked_for_more_candidates_than_the_final_limit() -> None:
    asked: list[int] = []

    async def search(request: SearchRequest) -> list[Document]:
        asked.append(request.limit)
        return []

    source = SearchProvider("index", search)
    async with running(source) as ctx:
        await hybrid_search(ctx, "q", [source], limit=3)
        await hybrid_search(ctx, "q", [source], limit=3, candidates=5)
    assert asked == [12, 5]


@pytest.mark.parametrize(
    ("query", "options", "message"),
    [
        (" ", {}, "query: must be a non-empty string"),
        ("q", {"sources": []}, "sources: give at least one SearchProvider"),
        ("q", {"sources": "twice"}, "sources: names must be unique"),
        ("q", {"limit": 0}, "limit: must be at least 1"),
        ("q", {"limit": 5, "candidates": 2}, "candidates: must be at least limit"),
        ("q", {"weights": [1.0, 2.0]}, "weights: give one weight per source"),
        ("q", {"timeout": 0}, "timeout: must be a positive number"),
        ("q", {"timeout": "1"}, "timeout: must be a positive number"),
        ("q", {"candidates": 7.5}, "candidates: must be at least limit"),
        ("q", {"candidates": True}, "candidates: must be at least limit"),
        ("q", {"minimum_score": "0.5"}, "minimum_score: must be a finite number"),
        ("q", {"minimum_score": math.nan}, "minimum_score: must be a finite number"),
        ("q", {"weights": [-1.0]}, "weights: must be finite non-negative numbers"),
        ("q", {"weights": ["1"]}, "weights: must be finite non-negative numbers"),
        ("q", {"reranker": "rr"}, "reranker: give a ModelProvider or a RerankProvider"),
        ("q" * 5000, {"reranker": RERANKER}, "query: must be 1 to 4096 characters"),
    ],
)
async def test_inconsistent_arguments_are_refused_before_any_search(
    query: str, options: dict[str, Any], message: str
) -> None:
    asked: list[SearchRequest] = []

    async def search(request: SearchRequest) -> list[Document]:
        asked.append(request)
        return list(FAQ)

    index = SearchProvider("index", search)
    sources = options.pop("sources", [index])
    if sources == "twice":
        sources = [index, index]
    async with running(index, RERANKER) as ctx:
        with pytest.raises(ValueError, match=message):
            await hybrid_search(ctx, query, sources, **options)
    assert asked == []


@pytest.mark.parametrize(
    "error",
    [
        LabelError("flow"),
        AuditUnavailable("down"),
        RunNotActive("closed"),
        SecurityConfigurationError("x"),
        SdkError("runtime"),
        JournalUnavailable("journal"),
        ToolOutcomeUnconfirmed("fx", EffectState.UNKNOWN, module="m"),
        WorkAbandoned("abandoned"),
        BundleRejected(BundleRejection.FORGED),
        StateAppendFailed("state log"),
        UnverifiableValue("value"),
    ],
)
async def test_runtime_and_policy_errors_are_raised_not_counted_as_a_failed_source(
    error: Exception,
) -> None:
    index = keyword_search("index", FAQ)
    bad = failing_source("bad", error)
    async with running(index, bad) as ctx:
        with pytest.raises(type(error)):
            await hybrid_search(ctx, "refunded", [bad, index])


async def test_a_malformed_provider_response_is_a_failed_source() -> None:
    index = keyword_search("index", FAQ)

    async def malformed(request: SearchRequest) -> Mapping[str, Any]:
        return {"documents": "not a list"}

    bad = SearchProvider("bad", malformed)
    async with running(index, bad) as ctx:
        found = await hybrid_search(ctx, "refunded", [bad, index])
    assert found.failures == (SourceFailure("bad", "SearchResponseInvalid"),)


class ProviderOwnError(Exception): ...


@pytest.mark.parametrize(
    "error", [ProviderOwnError("down"), KeyError("documents"), OSError("reset")]
)
async def test_an_error_defined_outside_the_runtime_is_a_failed_source(error: Exception) -> None:
    index = keyword_search("index", FAQ)
    bad = failing_source("bad", error)
    async with running(index, bad) as ctx:
        found = await hybrid_search(ctx, "refunded", [bad, index])
    assert found.failures == (SourceFailure("bad", type(error).__name__),)


async def test_a_candidate_the_reranker_cannot_take_is_raised_not_a_failed_reranker() -> None:
    long = Document("long", "word " * 7000)
    keywords = fixed_source("keywords", REFUND, long)
    ranked: list[RerankRequest] = []

    async def rank(request: RerankRequest) -> Mapping[str, Any]:
        ranked.append(request)
        return await scores_by_length(request)

    reranker = RerankProvider("rr", rank)
    async with running(keywords, reranker) as ctx:
        with pytest.raises(ValueError, match="documents: invalid document"):
            await hybrid_search(ctx, "policy", [keywords], reranker=reranker)
    assert ranked == []


@pytest.mark.parametrize(
    "error", [KeyError("api_key missing"), ConnectionError("down"), ValueError("bad model")]
)
async def test_an_error_from_the_reranker_call_falls_back_to_the_fused_order(
    error: Exception,
) -> None:
    keywords = fixed_source("keywords", REFUND, SHIPPING)

    async def rank(request: RerankRequest) -> Mapping[str, Any]:
        raise error

    reranker = RerankProvider("rr", rank)
    async with running(keywords, reranker) as ctx:
        found = await hybrid_search(ctx, "policy", [keywords], reranker=reranker)
    assert [document.id for document in found.documents] == ["refund", "shipping"]
    assert found.failures == (SourceFailure("rr", type(error).__name__),)
