import asyncio
import math
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass

from tystio.agent.blocks import ranking
from tystio.agent.blocks.repository.model import ModelProvider
from tystio.agent.blocks.repository.provider import ResponseInvalid
from tystio.agent.blocks.repository.search import Document, SearchProvider
from tystio.agent.blocks.rerank import MAX_DOCUMENTS, RerankProvider, rerank
from tystio.agent.blocks.rerank.service import valid_documents
from tystio.agent.blocks.retrieve import retrieve
from tystio.agent.kernel.checks import is_count, require_count, require_nonempty_text
from tystio.agent.sdk import Context, SdkError, block

__all__ = ["SearchFailed", "SearchResults", "SourceFailure", "hybrid_search"]

MODULE = "recipes/hybrid_search.py"
CANDIDATES_PER_RESULT = 4
RUNTIME_PACKAGE = "tystio.agent"


def is_source_failure(error: Exception) -> bool:
    """A malformed response or an error class defined outside ``tystio.agent``; others propagate."""
    # Why: arguments and candidates are checked before any call, so a built-in error that still
    # comes out of a call was raised by the provider, not by tystio's own checks.
    if isinstance(error, ResponseInvalid):
        return True
    module = type(error).__module__
    return module != RUNTIME_PACKAGE and not module.startswith(f"{RUNTIME_PACKAGE}.")


@dataclass(frozen=True)
class SourceFailure:
    source: str
    reason: str


@dataclass(frozen=True)
class SearchResults:
    documents: tuple[Document, ...]
    failures: tuple[SourceFailure, ...] = ()

    @property
    def partial(self) -> bool:
        return bool(self.failures)


class SearchFailed(SdkError):
    def __init__(self, failures: tuple[SourceFailure, ...]) -> None:
        described = ", ".join(f"{failure.source} ({failure.reason})" for failure in failures)
        super().__init__(f"{MODULE}: sources: every source failed: {described}")
        self.failures = failures


def is_finite_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def require_sources(sources: Sequence[SearchProvider], weights: Sequence[float] | None) -> None:
    if not sources or not all(isinstance(source, SearchProvider) for source in sources):
        raise ValueError(f"{MODULE}: sources: give at least one SearchProvider")
    if len({source.name for source in sources}) != len(sources):
        raise ValueError(f"{MODULE}: sources: names must be unique")
    if weights is not None and len(weights) != len(sources):
        raise ValueError(f"{MODULE}: weights: give one weight per source")
    if weights is not None and not all(
        is_finite_number(weight) and weight >= 0 for weight in weights
    ):
        raise ValueError(f"{MODULE}: weights: must be finite non-negative numbers")


def require_consistent_arguments(
    query: str,
    limit: int,
    candidates: int | None,
    reranker: ModelProvider | RerankProvider | None,
    *,
    minimum_score: float | None,
    timeout: float | None,
) -> None:
    require_nonempty_text(MODULE, "query", query)
    require_count(MODULE, "limit", limit, at_least=1)
    if candidates is not None and (not is_count(candidates) or candidates < limit):
        raise ValueError(f"{MODULE}: candidates: must be at least limit")
    if reranker is not None:
        if not isinstance(reranker, ModelProvider | RerankProvider):
            raise ValueError(f"{MODULE}: reranker: give a ModelProvider or a RerankProvider")
        valid_documents(query, (), limit)
    if minimum_score is not None and not is_finite_number(minimum_score):
        raise ValueError(f"{MODULE}: minimum_score: must be a finite number")
    if timeout is not None and not (is_finite_number(timeout) and timeout > 0):
        raise ValueError(f"{MODULE}: timeout: must be a positive number of seconds")


async def tolerated[T](
    call: Awaitable[T], name: str, timeout: float | None, *, require_all: bool
) -> T | SourceFailure:
    try:
        async with asyncio.timeout(timeout):
            return await call
    except Exception as error:
        if require_all or not is_source_failure(error):
            raise
        return SourceFailure(name, type(error).__name__)


async def fused_rankings(
    ctx: Context,
    answered: Sequence[tuple[Document, ...] | SourceFailure],
    weights: Sequence[float] | None,
) -> tuple[Document, ...]:
    rankings = [found for found in answered if not isinstance(found, SourceFailure)]
    if len(answered) == 1:
        return rankings[0]
    kept = None
    if weights is not None:
        kept = [
            weight
            for weight, found in zip(weights, answered, strict=True)
            if not isinstance(found, SourceFailure)
        ]
    return await ranking.merge(ctx, rankings, weights=kept)


@block(
    role="hybrid_search",
    description="Search several sources at once, fuse the rankings and optionally rerank",
)
async def hybrid_search(
    ctx: Context,
    query: str,
    sources: Sequence[SearchProvider],
    *,
    limit: int = 5,
    candidates: int | None = None,
    weights: Sequence[float] | None = None,
    reranker: ModelProvider | RerankProvider | None = None,
    minimum_score: float | None = None,
    timeout: float | None = None,
    require_all: bool = False,
) -> SearchResults:
    require_sources(sources, weights)
    require_consistent_arguments(
        query, limit, candidates, reranker, minimum_score=minimum_score, timeout=timeout
    )
    per_source = candidates or limit * CANDIDATES_PER_RESULT
    answered = await ctx.parallel(
        *(
            tolerated(
                retrieve(ctx, query, source=source, limit=per_source, minimum_score=minimum_score),
                source.name,
                timeout,
                require_all=require_all,
            )
            for source in sources
        )
    )
    failures = [found for found in answered if isinstance(found, SourceFailure)]
    if len(failures) == len(sources):
        raise SearchFailed(tuple(failures))
    fused = await fused_rankings(ctx, answered, weights)
    documents = fused[:limit]
    if reranker is not None and fused:
        valid_documents(query, fused[:MAX_DOCUMENTS], limit)
        reranked = await tolerated(
            rerank(ctx, query, fused[:MAX_DOCUMENTS], provider=reranker, limit=limit),
            reranker.name,
            timeout,
            require_all=require_all,
        )
        if isinstance(reranked, SourceFailure):
            failures.append(reranked)
        else:
            documents = reranked
    ctx.annotate("search", "partial" if failures else "complete")
    return SearchResults(documents, tuple(failures))
