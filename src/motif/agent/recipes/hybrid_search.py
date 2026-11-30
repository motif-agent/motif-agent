import asyncio
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.merge_ranked import merge_ranked
from motif.agent.blocks.repository.model import ModelProvider
from motif.agent.blocks.repository.provider import ResponseInvalid
from motif.agent.blocks.repository.search import Document, SearchProvider
from motif.agent.blocks.rerank import RerankProvider, rerank
from motif.agent.blocks.rerank.service import MAX_DOCUMENTS
from motif.agent.blocks.retrieve import retrieve
from motif.agent.core.audit import AuditRecordInvalid, AuditUnavailable
from motif.agent.core.authorization import ApprovalError, ApprovalStateInvalid
from motif.agent.core.bundle import PolicyStateInvalid
from motif.agent.core.digest import UnverifiableValue
from motif.agent.core.kernel import MediationDenied
from motif.agent.core.labels import LabelError
from motif.agent.core.principal import DelegationError
from motif.agent.core.run_identity import RunAdmissionRefused, RunNotOpen
from motif.agent.sdk import Context, SdkError, SecurityConfigurationError, block

__all__ = ["SearchFailed", "SearchResults", "SourceFailure", "hybrid_search"]

MODULE = "recipes/hybrid_search.py"
CANDIDATES_PER_RESULT = 4
RUNTIME_FAILURES: tuple[type[BaseException], ...] = (
    MediationDenied,
    AuditUnavailable,
    AuditRecordInvalid,
    LabelError,
    DelegationError,
    ApprovalError,
    ApprovalStateInvalid,
    PolicyStateInvalid,
    SecurityConfigurationError,
    RunNotOpen,
    RunAdmissionRefused,
    UnverifiableValue,
)


def is_source_failure(error: Exception) -> bool:
    if isinstance(error, RUNTIME_FAILURES):
        return False
    return not isinstance(error, SdkError) or isinstance(error, ResponseInvalid)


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


def require_consistent_arguments(
    query: str,
    sources: Sequence[SearchProvider],
    limit: int,
    candidates: int | None,
    weights: Sequence[float] | None,
    timeout: float | None,
) -> None:
    if not isinstance(query, str) or not query.strip():
        raise ValueError(f"{MODULE}: query: must be a non-empty string")
    if not sources or not all(isinstance(source, SearchProvider) for source in sources):
        raise ValueError(f"{MODULE}: sources: give at least one SearchProvider")
    if len({source.name for source in sources}) != len(sources):
        raise ValueError(f"{MODULE}: sources: names must be unique")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f"{MODULE}: limit: must be at least 1")
    if candidates is not None and (isinstance(candidates, bool) or candidates < limit):
        raise ValueError(f"{MODULE}: candidates: must be at least limit")
    if weights is not None and len(weights) != len(sources):
        raise ValueError(f"{MODULE}: weights: give one weight per source")
    if timeout is not None and not (math.isfinite(timeout) and timeout > 0):
        raise ValueError(f"{MODULE}: timeout: must be a positive number of seconds")


async def tolerated[T](
    call: Any, name: str, timeout: float | None, require_all: bool
) -> T | SourceFailure:
    try:
        async with asyncio.timeout(timeout):
            result: T = await call
            return result
    except Exception as error:
        if require_all or not is_source_failure(error):
            raise
        return SourceFailure(name, type(error).__name__)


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
    require_consistent_arguments(query, sources, limit, candidates, weights, timeout)
    per_source = candidates or limit * CANDIDATES_PER_RESULT
    answered = await ctx.parallel(
        *(
            tolerated(
                retrieve(ctx, query, source=source, limit=per_source, minimum_score=minimum_score),
                source.name,
                timeout,
                require_all,
            )
            for source in sources
        )
    )
    failures = [found for found in answered if isinstance(found, SourceFailure)]
    if len(failures) == len(sources):
        raise SearchFailed(tuple(failures))
    rankings = [found for found in answered if not isinstance(found, SourceFailure)]
    fused: tuple[Document, ...] = rankings[0]
    if len(sources) > 1:
        kept = (
            None
            if weights is None
            else [
                weight
                for weight, found in zip(weights, answered, strict=True)
                if not isinstance(found, SourceFailure)
            ]
        )
        fused = await merge_ranked(ctx, rankings, weights=kept)
    documents = fused[:limit]
    if reranker is not None and fused:
        reranked = await tolerated(
            rerank(ctx, query, fused[:MAX_DOCUMENTS], provider=reranker, limit=limit),
            reranker.name,
            timeout,
            require_all,
        )
        if isinstance(reranked, SourceFailure):
            failures.append(reranked)
        else:
            documents = reranked
    ctx.annotate("search", "partial" if failures else "complete")
    return SearchResults(documents, tuple(failures))
