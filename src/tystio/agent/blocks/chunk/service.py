import re
import unicodedata
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from tystio.agent.blocks.document.service import MAX_PAGE_CHARS, MAX_PAGES, ParsedDocument
from tystio.agent.blocks.repository.search import Document
from tystio.agent.kernel.checks import is_count

MODULE = "blocks/chunk/service.py"

MAX_DOCUMENT_CHARS = MAX_PAGES * MAX_PAGE_CHARS
MAX_CHUNKS = 100_000

PARAGRAPH_BREAK = "\n\n"
LINE_BREAK = "\n"
SENTENCE_END = re.compile(r"[.!?](?=\s)|[。！？．]")
WHITESPACE = re.compile(r"\s+")
JOINER = "\u200d"
COMBINING_CATEGORIES = frozenset({"Mn", "Mc", "Me"})
SPACING_VOWELS = frozenset("\u0e33\u0eb3")
ATTACHED_RANGES = (
    (0x1160, 0x11FF),
    (0xD7B0, 0xD7FF),
    (0xFE00, 0xFE0F),
    (0x1F3FB, 0x1F3FF),
    (0xE0020, 0xE007F),
)
REGIONAL_INDICATORS = (0x1F1E6, 0x1F1FF)


@dataclass(frozen=True)
class Section:
    text: str
    metadata: Mapping[str, Any]


def require_sizes(size: int, overlap: int) -> None:
    if not is_count(size) or size < 1:
        raise ValueError(f"{MODULE}: size: must be a positive integer")
    if not is_count(overlap) or not 0 <= overlap <= size // 2:
        raise ValueError(f"{MODULE}: overlap: must be from 0 to half of size")


def last_match_end(pattern: re.Pattern[str], text: str, start: int, end: int) -> int | None:
    found = None
    for match in pattern.finditer(text, start, end):
        found = match.end()
    return found


def boundary(text: str, start: int, end: int) -> int:
    for separator in (PARAGRAPH_BREAK, LINE_BREAK):
        found = text.rfind(separator, start, end)
        if found >= 0:
            return found + len(separator)
    for pattern in (SENTENCE_END, WHITESPACE):
        found_end = last_match_end(pattern, text, start, end)
        if found_end is not None:
            return found_end
    return end


def attaches_to_previous(character: str) -> bool:
    """A combining mark, joiner, selector, modifier, Hangul vowel or tail stays on its base."""
    code = ord(character)
    return (
        unicodedata.category(character) in COMBINING_CATEGORIES
        or character == JOINER
        or character in SPACING_VOWELS
        or any(first <= code <= last for first, last in ATTACHED_RANGES)
    )


def is_regional_indicator(character: str) -> bool:
    return REGIONAL_INDICATORS[0] <= ord(character) <= REGIONAL_INDICATORS[1]


def splits_flag(text: str, index: int, floor: int) -> bool:
    """Regional indicators pair up counting from ``floor``, a known character boundary."""
    if not (is_regional_indicator(text[index - 1]) and is_regional_indicator(text[index])):
        return False
    first = index - 1
    while first > floor and is_regional_indicator(text[first - 1]):
        first -= 1
    return (index - first) % 2 == 1


def splits_cluster(text: str, index: int, floor: int) -> bool:
    """True when a cut before ``text[index]``, inside the text, splits a perceived character."""
    before = text[index - 1]
    if before == JOINER or (before == "\r" and text[index] == "\n"):
        return True
    return attaches_to_previous(text[index]) or splits_flag(text, index, floor)


def cluster_end(text: str, start: int, end: int) -> int:
    """Move a cut back to a character boundary; a cluster longer than the chunk is still cut."""
    cut = end
    while cut > start and splits_cluster(text, cut, start):
        cut -= 1
    return cut if cut > start else end


def cluster_start(text: str, start: int, end: int, floor: int) -> int:
    """Move a start forward to a character boundary, never past the end of the last chunk."""
    while start < end and splits_cluster(text, start, floor):
        start += 1
    return start


def next_start(text: str, start: int, end: int) -> int:
    while start < end and text[start].isspace():
        start += 1
    return start


def overlapping_start(text: str, end: int, overlap: int) -> int:
    if overlap == 0:
        return end
    start = end - overlap
    space = WHITESPACE.search(text, start, end)
    return start if space is None else space.end()


def spans(text: str, size: int, overlap: int) -> Iterator[tuple[int, int]]:
    start = next_start(text, 0, len(text))
    earliest_cut = overlap + (size - overlap) // 2
    while start < len(text):
        limit = start + size
        if limit >= len(text):
            end = len(text)
        else:
            end = cluster_end(text, start, boundary(text, start + earliest_cut, limit))
        yield start, end
        if end >= len(text):
            return
        following = max(overlapping_start(text, end, overlap), start + 1)
        start = next_start(text, cluster_start(text, following, end, start), len(text))


def sections_of(document: str | Document | ParsedDocument) -> tuple[Section, ...]:
    if isinstance(document, str):
        return (Section(document, {}),)
    if isinstance(document, Document):
        return (Section(document.text, document.metadata),)
    return tuple(
        Section(page.text, {"page": page.number, "source_digest": document.source_digest})
        for page in document.pages
    )


def chunks_of(
    document: str | Document | ParsedDocument, document_id: str, size: int, overlap: int
) -> tuple[Document, ...]:
    sections = sections_of(document)
    if sum(len(section.text) for section in sections) > MAX_DOCUMENT_CHARS:
        raise ValueError(f"{MODULE}: document: must not exceed {MAX_DOCUMENT_CHARS} characters")
    pieces: list[Document] = []
    for section in sections:
        for start, end in spans(section.text, size, overlap):
            number = len(pieces) + 1
            if number > MAX_CHUNKS:
                raise ValueError(
                    f"{MODULE}: size: makes more than {MAX_CHUNKS} chunks; use a larger size"
                )
            metadata = {
                **section.metadata,
                "parent_id": document_id,
                "chunk": number,
                "start": start,
                "end": end,
            }
            pieces.append(
                Document(f"{document_id}#{number}", section.text[start:end], None, metadata)
            )
    return tuple(pieces)
