from collections.abc import Sequence

from tystio.agent.blocks.repository.search import Document


def scoring_at_least(documents: Sequence[Document], minimum_score: float) -> tuple[Document, ...]:
    return tuple(
        document
        for document in documents
        if document.score is not None and document.score >= minimum_score
    )
