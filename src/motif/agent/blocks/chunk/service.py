import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.parse_document.service import ParsedDocument
from motif.agent.blocks.repository.search import Document

PARAGRAPH_BREAK = "\n\n"
LINE_BREAK = "\n"
SENTENCE_END = re.compile(r"[.!?。！？](?=\s)")
WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Section:
    text: str
    metadata: Mapping[str, Any]


def require_sizes(size: int, overlap: int) -> None:
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ValueError("blocks/chunk/service.py: size: must be a positive integer")
    if isinstance(overlap, bool) or not isinstance(overlap, int) or not 0 <= overlap <= size // 2:
        raise ValueError("blocks/chunk/service.py: overlap: must be from 0 to half of size")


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
        end = len(text) if limit >= len(text) else boundary(text, start + earliest_cut, limit)
        yield start, end
        if end >= len(text):
            return
        start = next_start(text, max(overlapping_start(text, end, overlap), start + 1), len(text))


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
    pieces: list[Document] = []
    for section in sections_of(document):
        for start, end in spans(section.text, size, overlap):
            number = len(pieces) + 1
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
