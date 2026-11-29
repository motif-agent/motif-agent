from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction

from motif.agent.blocks.repository.search import Document


def fuse_by_reciprocal_rank(rankings: Sequence[Sequence[Document]], k: int) -> tuple[Document, ...]:
    first_seen: dict[str, Document] = {}
    fused: dict[str, Fraction] = {}
    for ranking in rankings:
        counted: set[str] = set()
        for rank, document in enumerate(ranking, start=1):
            if document.id in counted:
                continue
            counted.add(document.id)
            first_seen.setdefault(document.id, document)
            fused[document.id] = fused.get(document.id, Fraction(0)) + Fraction(1, k + rank)
    ordered = sorted(first_seen, key=lambda identifier: fused[identifier], reverse=True)
    return tuple(
        replace(first_seen[identifier], score=float(fused[identifier])) for identifier in ordered
    )
