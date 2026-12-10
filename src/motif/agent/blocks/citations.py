import re
import unicodedata
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any

MODULE = "blocks/citations.py"

MINIMUM_QUOTE_WORD_CHARACTERS = 6
WORD_CHARACTER = re.compile(r"\w")
EVIDENCE_NOT_FOUND = "evidence_not_found"
QUOTE_TOO_SHORT = "quote_too_short"
QUOTE_MISMATCH = "quote_mismatch"
JOINING_SCRIPTS = frozenset({"LATIN", "GREEK", "CYRILLIC"})
SCRIPT_NAME_WORDS = 2
FULL_WIDTH_FIRST = 0xFF01
FULL_WIDTH_LAST = 0xFF5E
FULL_WIDTH_OFFSET = 0xFEE0
SINGLE_QUOTES = "\u2018\u2019\u201a\u201b"
DOUBLE_QUOTES = "\u201c\u201d\u201e\u201f"
QUOTE_FOLD: Mapping[int, str] = MappingProxyType(
    {
        **{
            code: chr(code - FULL_WIDTH_OFFSET)
            for code in range(FULL_WIDTH_FIRST, FULL_WIDTH_LAST + 1)
        },
        **dict.fromkeys(map(ord, SINGLE_QUOTES), "'"),
        **dict.fromkeys(map(ord, DOUBLE_QUOTES), '"'),
        ord("\u3000"): " ",
        ord("\u2026"): "...",
    }
)


class EvidenceConflict(ValueError): ...


def comparable_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def is_substantial(quote: str) -> bool:
    return len(WORD_CHARACTER.findall(quote)) >= MINIMUM_QUOTE_WORD_CHARACTERS


def quotable_text(text: str) -> str:
    """``comparable_text`` with full-width ASCII, curly quotes and the ellipsis folded."""
    return comparable_text(text.translate(QUOTE_FOLD))


def comparable_documents(documents: Mapping[str, str]) -> dict[str, str]:
    return {identifier: quotable_text(text) for identifier, text in documents.items()}


def citation_problem(evidence_id: str, quote: str, documents: Mapping[str, str]) -> str | None:
    if evidence_id not in documents:
        return EVIDENCE_NOT_FOUND
    if not is_substantial(quote):
        return QUOTE_TOO_SHORT
    if not occurs_whole(quotable_text(quote), documents[evidence_id]):
        return QUOTE_MISMATCH
    return None


def is_joining(character: str) -> bool:
    """A digit, or a letter of a script that separates words with spaces, continues a word."""
    if character.isdecimal():
        return True
    words = unicodedata.name(character, "").split()[:SCRIPT_NAME_WORDS]
    return character.isalpha() and not JOINING_SCRIPTS.isdisjoint(words)


def cuts_between(before: str, after: str) -> bool:
    if unicodedata.category(after).startswith("M"):
        return True
    return is_joining(before) and is_joining(after)


def has_clean_edges(quote: str, document: str, start: int) -> bool:
    end = start + len(quote)
    if start > 0 and cuts_between(document[start - 1], quote[0]):
        return False
    return not (end < len(document) and cuts_between(quote[-1], document[end]))


def occurs_whole(quote: str, document: str) -> bool:
    """True when the quote occurs in the document without cutting a word or a number."""
    start = document.find(quote)
    while start >= 0:
        if has_clean_edges(quote, document, start):
            return True
        start = document.find(quote, start + 1)
    return False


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
