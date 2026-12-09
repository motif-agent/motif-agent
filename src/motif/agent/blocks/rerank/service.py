import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from motif.agent.blocks.common import float_of
from motif.agent.blocks.repository.provider import ResponseInvalid
from motif.agent.blocks.repository.search import Document
from motif.agent.core.checks import require_count

MAX_QUERY_CHARS = 4096
MAX_DOCUMENTS = 100
MAX_DOCUMENT_ID_CHARS = 256
MAX_DOCUMENT_TEXT_CHARS = 32768


class RerankResponseInvalid(ResponseInvalid): ...


def valid_documents(query: str, documents: Sequence[Document], limit: int) -> None:
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
        raise ValueError("blocks/rerank/service.py: query: must be 1 to 4096 characters")
    require_count("blocks/rerank/service.py", "limit", limit, at_least=1)
    if len(documents) > MAX_DOCUMENTS:
        raise ValueError("blocks/rerank/service.py: documents: at most 100 documents")
    if any(
        not isinstance(item, Document)
        or not item.id
        or len(item.id) > MAX_DOCUMENT_ID_CHARS
        or len(item.text) > MAX_DOCUMENT_TEXT_CHARS
        for item in documents
    ):
        raise ValueError("blocks/rerank/service.py: documents: invalid document")
    if len({document.id for document in documents}) != len(documents):
        raise ValueError("blocks/rerank/service.py: documents: duplicate identifiers")


def ranked_documents(
    documents: Sequence[Document], response: Mapping[str, Any], limit: int
) -> tuple[Document, ...]:
    scores = response.get("scores")
    identifiers = {document.id for document in documents}
    if not isinstance(scores, dict) or scores.keys() != identifiers:
        raise RerankResponseInvalid(
            "blocks/rerank/service.py: scores: must cover exactly the input identifiers"
        )
    for score in scores.values():
        number = float_of(score)
        if number is None or not math.isfinite(number):
            raise RerankResponseInvalid("blocks/rerank/service.py: score: must be a finite number")
    ordered = sorted(
        documents,
        key=lambda document: float(scores[document.id]),
        reverse=True,
    )
    return tuple(
        replace(document, score=float(scores[document.id])) for document in ordered[:limit]
    )
