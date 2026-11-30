from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.answer import Answer, answer
from motif.agent.blocks.answer.block import DEFAULT_PROMPT
from motif.agent.blocks.pack_context import Dropped, Measure, pack_context
from motif.agent.blocks.pack_context.block import require_consistent_arguments as require_packable
from motif.agent.blocks.repository.model import ModelProvider, require_attempts
from motif.agent.blocks.repository.search import Document, SearchProvider
from motif.agent.blocks.rerank import RerankProvider
from motif.agent.blocks.values import json_value
from motif.agent.recipes.hybrid_search import SourceFailure, hybrid_search
from motif.agent.sdk import Context, block

__all__ = ["GroundedAnswer", "answer_from_documents", "answer_from_sources"]

DEFAULT_BUDGET = 6000
DEFAULT_ATTEMPTS = 2


@dataclass(frozen=True)
class GroundedAnswer:
    answer: Answer
    documents: tuple[Document, ...]
    dropped: tuple[Dropped, ...] = ()
    failures: tuple[SourceFailure, ...] = ()

    @property
    def text(self) -> str | None:
        return self.answer.text

    @property
    def abstained(self) -> bool:
        return self.answer.abstained

    @property
    def cited(self) -> tuple[Document, ...]:
        cited = set(self.answer.cited_ids)
        return tuple(document for document in self.documents if document.id in cited)

    @property
    def value(self) -> Any:
        return json_value(self.answer)

    @property
    def evidence(self) -> tuple[Any, ...]:
        return (json_value(self.documents),)


@block(
    role="grounded_answer",
    description="Fit documents into a budget and answer with verbatim citations",
)
async def answer_from_documents(
    ctx: Context,
    question: str,
    documents: Sequence[Document],
    *,
    model: ModelProvider,
    budget: int = DEFAULT_BUDGET,
    measure: Measure = len,
    attempts: int = DEFAULT_ATTEMPTS,
    prompt: str = DEFAULT_PROMPT,
    parameters: Mapping[str, Any] | None = None,
) -> GroundedAnswer:
    context = await pack_context(ctx, documents, budget=budget, measure=measure)
    found = await answer(
        ctx,
        model,
        question,
        context.documents,
        prompt=prompt,
        parameters=parameters,
        attempts=attempts,
    )
    return GroundedAnswer(found, context.documents, context.dropped)


@block(
    role="grounded_rag",
    description="Search sources, answer only from what was found and cite every claim",
)
async def answer_from_sources(
    ctx: Context,
    question: str,
    sources: Sequence[SearchProvider],
    *,
    model: ModelProvider,
    limit: int = 5,
    reranker: ModelProvider | RerankProvider | None = None,
    weights: Sequence[float] | None = None,
    budget: int = DEFAULT_BUDGET,
    attempts: int = DEFAULT_ATTEMPTS,
    timeout: float | None = None,
    require_all: bool = False,
) -> GroundedAnswer:
    require_packable((), budget, 0, None)
    require_attempts(attempts, "recipes/grounded_rag.py")
    found = await hybrid_search(
        ctx,
        question,
        sources,
        limit=limit,
        weights=weights,
        reranker=reranker,
        timeout=timeout,
        require_all=require_all,
    )
    grounded = await answer_from_documents(
        ctx, question, found.documents, model=model, budget=budget, attempts=attempts
    )
    if found.failures:
        ctx.annotate("search", "partial")
    return GroundedAnswer(grounded.answer, grounded.documents, grounded.dropped, found.failures)
