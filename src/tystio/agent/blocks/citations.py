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
NUMBER_SEPARATORS = frozenset(".,'\u066b\u066c")
NUMBER_SIGNS = frozenset("+-\u2212")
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


def evidence_key(value: Any) -> str | None:
    """The cited id as written; an integer reads as its digits, anything else as no id."""
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def citation_problem(
    evidence_id: str | None, quote: str, documents: Mapping[str, str]
) -> str | None:
    if evidence_id is None or evidence_id not in documents:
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


def is_digit_at(text: str, index: int) -> bool:
    return 0 <= index < len(text) and text[index].isdecimal()


def splits_number(text: str, index: int) -> bool:
    """A separator between two digits, or a sign leading a number, binds it to the digits."""
    before, after = text[index - 1], text[index]
    if before in NUMBER_SEPARATORS:
        return after.isdecimal() and is_digit_at(text, index - 2)
    if after in NUMBER_SEPARATORS:
        return before.isdecimal() and is_digit_at(text, index + 1)
    leading = index < 2 or not is_joining(text[index - 2])
    return before in NUMBER_SIGNS and after.isdecimal() and leading


def cuts_at(text: str, index: int) -> bool:
    """True when an edge between ``text[index - 1]`` and ``text[index]`` splits a word."""
    if index <= 0 or index >= len(text):
        return False
    before, after = text[index - 1], text[index]
    if unicodedata.category(after).startswith("M"):
        return True
    return (is_joining(before) and is_joining(after)) or splits_number(text, index)


def has_clean_edges(quote: str, document: str, start: int) -> bool:
    return not (cuts_at(document, start) or cuts_at(document, start + len(quote)))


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
