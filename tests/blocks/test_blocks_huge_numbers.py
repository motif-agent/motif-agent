import json

import pytest

from tystio.agent.blocks.repository.master import MasterResponseInvalid, score_of
from tystio.agent.blocks.repository.model import ModelResponseInvalid, embedded_vector
from tystio.agent.blocks.repository.search import Document, SearchResponseInvalid, document_from
from tystio.agent.blocks.rerank.service import RerankResponseInvalid, ranked_documents

HUGE = json.loads("1" + "0" * 400)


def test_a_huge_rerank_score_is_an_invalid_response() -> None:
    documents = (Document("a", "text"),)
    with pytest.raises(RerankResponseInvalid, match="score: must be a finite number"):
        ranked_documents(documents, {"scores": {"a": HUGE}}, 1)
    assert ranked_documents(documents, {"scores": {"a": 10**20}}, 1)[0].score == 1e20


def test_a_huge_vector_element_is_an_invalid_response() -> None:
    with pytest.raises(ModelResponseInvalid, match="elements must be finite numbers"):
        embedded_vector([0.5, HUGE])
    assert embedded_vector([1, 0.5]) == (1.0, 0.5)


def test_a_huge_search_score_is_an_invalid_response() -> None:
    with pytest.raises(SearchResponseInvalid, match="score: must be a number"):
        document_from({"id": "a", "text": "t", "score": HUGE})
    assert document_from({"id": "a", "text": "t", "score": 2}).score == 2.0


def test_a_huge_master_score_is_an_invalid_response() -> None:
    with pytest.raises(MasterResponseInvalid, match="score: must be a number"):
        score_of(HUGE)
    assert score_of(3) == 3.0
