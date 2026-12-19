import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from tystio.agent.blocks.common import float_of
from tystio.agent.blocks.repository.provider import ResponseInvalid
from tystio.agent.blocks.repository.search import Document
from tystio.agent.kernel.checks import require_count

MODULE = "blocks/rerank/service.py"

MAX_QUERY_CHARS = 4096
MAX_DOCUMENTS = 100
MAX_DOCUMENT_ID_CHARS = 256
MAX_DOCUMENT_TEXT_CHARS = 32768
RERANK_PROMPT = (
    "Rank every input document for relevance to the query. Return a JSON object with 'scores' "
    "mapping every original document id to a finite numerical relevance score. Do not add or "
    "omit ids."
)


class RerankResponseInvalid(ResponseInvalid): ...


def valid_documents(query: str, documents: Sequence[Document], limit: int) -> None:
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
        raise ValueError(f"{MODULE}: query: must be 1 to {MAX_QUERY_CHARS} characters")
    require_count(MODULE, "limit", limit, at_least=1)
    if len(documents) > MAX_DOCUMENTS:
        raise ValueError(f"{MODULE}: documents: at most {MAX_DOCUMENTS} documents")
    if any(
        not isinstance(item, Document)
        or not item.id
        or len(item.id) > MAX_DOCUMENT_ID_CHARS
        or len(item.text) > MAX_DOCUMENT_TEXT_CHARS
        for item in documents
    ):
        raise ValueError(f"{MODULE}: documents: invalid document")
    if len({document.id for document in documents}) != len(documents):
        raise ValueError(f"{MODULE}: documents: duplicate identifiers")


def ranked_documents(
    documents: Sequence[Document], response: Mapping[str, Any], limit: int
) -> tuple[Document, ...]:
    scores = response.get("scores")
    identifiers = {document.id for document in documents}
    if not isinstance(scores, dict) or scores.keys() != identifiers:
        raise RerankResponseInvalid(f"{MODULE}: scores: must cover exactly the input identifiers")
    for score in scores.values():
        number = float_of(score)
        if number is None or not math.isfinite(number):
            raise RerankResponseInvalid(f"{MODULE}: score: must be a finite number")
    ordered = sorted(
        documents,
        key=lambda document: float(scores[document.id]),
        reverse=True,
    )
    return tuple(
        replace(document, score=float(scores[document.id])) for document in ordered[:limit]
    )
