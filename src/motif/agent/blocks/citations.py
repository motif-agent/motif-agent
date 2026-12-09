import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

MODULE = "blocks/citations.py"

MINIMUM_QUOTE_WORD_CHARACTERS = 6
WORD_CHARACTER = re.compile(r"\w")
EVIDENCE_NOT_FOUND = "evidence_not_found"
QUOTE_TOO_SHORT = "quote_too_short"
QUOTE_MISMATCH = "quote_mismatch"


class EvidenceConflict(ValueError): ...


def comparable_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def is_substantial(quote: str) -> bool:
    return len(WORD_CHARACTER.findall(quote)) >= MINIMUM_QUOTE_WORD_CHARACTERS


def comparable_documents(documents: Mapping[str, str]) -> dict[str, str]:
    return {identifier: comparable_text(text) for identifier, text in documents.items()}


def citation_problem(evidence_id: str, quote: str, documents: Mapping[str, str]) -> str | None:
    if evidence_id not in documents:
        return EVIDENCE_NOT_FOUND
    if not is_substantial(quote):
        return QUOTE_TOO_SHORT
    if comparable_text(quote) not in documents[evidence_id]:
        return QUOTE_MISMATCH
    return None


def is_document(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("id"), str)
        and isinstance(value.get("text"), str)
    )


def documents_in(value: Any) -> Iterable[tuple[str, str]]:
    if is_document(value):
        yield value["id"], value["text"]
    elif isinstance(value, list):
        for item in value:
            yield from documents_in(item)
    elif isinstance(value, dict) and all(isinstance(text, str) for text in value.values()):
        yield from value.items()


def evidence_documents(values: Iterable[Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    for value in values:
        for identifier, text in documents_in(value):
            if found.setdefault(identifier, text) != text:
                raise EvidenceConflict(
                    f"{MODULE}: evidence: '{identifier}' is given with two texts"
                )
    return found
