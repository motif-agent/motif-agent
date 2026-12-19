from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from tystio.agent.blocks.citations import comparable_text
from tystio.agent.blocks.repository.search import Document
from tystio.agent.kernel.checks import is_count

MODULE = "blocks/context/service.py"

type Measure = Callable[[str], int]
DropReason = Literal["duplicate", "over_budget", "over_limit"]


@dataclass(frozen=True)
class Dropped:
    id: str
    reason: DropReason


@dataclass(frozen=True)
class Packed:
    documents: tuple[Document, ...]
    dropped: tuple[Dropped, ...]
    used: int
    budget: int

    @property
    def remaining(self) -> int:
        return self.budget - self.used


def measured(measure: Measure, text: str) -> int:
    size = measure(text)
    if not is_count(size) or size < 0:
        raise ValueError(f"{MODULE}: measure: must return a non-negative int")
    return size


def packed(
    documents: Sequence[Document],
    budget: int,
    measure: Measure,
    per_document: int,
    *,
    limit: int | None,
) -> Packed:
    kept: list[Document] = []
    dropped: list[Dropped] = []
    seen_ids: set[str] = set()
    seen_texts: set[str] = set()
    used = 0
    for document in documents:
        text = comparable_text(document.text)
        if document.id in seen_ids or text in seen_texts:
            dropped.append(Dropped(document.id, "duplicate"))
            continue
        seen_ids.add(document.id)
        seen_texts.add(text)
        if limit is not None and len(kept) >= limit:
            dropped.append(Dropped(document.id, "over_limit"))
            continue
        cost = measured(measure, document.text) + per_document
        if used + cost > budget:
            dropped.append(Dropped(document.id, "over_budget"))
            continue
        kept.append(document)
        used += cost
    return Packed(tuple(kept), tuple(dropped), used, budget)
