from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction

from tystio.agent.blocks.repository.search import Document


def fuse_by_reciprocal_rank(
    rankings: Sequence[Sequence[Document]], k: int, weights: Sequence[Fraction] | None = None
) -> tuple[Document, ...]:
    first_seen: dict[str, Document] = {}
    fused: dict[str, Fraction] = {}
    for position, ranking in enumerate(rankings):
        weight = Fraction(1) if weights is None else weights[position]
        counted: set[str] = set()
        for rank, document in enumerate(ranking, start=1):
            if document.id in counted:
                continue
            counted.add(document.id)
            first_seen.setdefault(document.id, document)
            fused[document.id] = fused.get(document.id, Fraction(0)) + weight / (k + rank)
    ordered = sorted(first_seen, key=lambda identifier: fused[identifier], reverse=True)
    return tuple(
        replace(first_seen[identifier], score=float(fused[identifier])) for identifier in ordered
    )
