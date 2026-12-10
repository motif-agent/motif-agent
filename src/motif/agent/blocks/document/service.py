from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.repository.provider import ResponseInvalid
from motif.agent.core.digest import digest_of_bytes

MODULE = "blocks/document/service.py"

MAX_BYTES = 4 * 1024 * 1024
MAX_PAGES = 100
MAX_PAGE_CHARS = 100000
MEDIA_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg"})
PARSE_PROMPT = (
    "Extract the document text faithfully. Return a JSON object with 'pages' "
    "containing consecutive 1-based page numbers and text. Do not invent content."
)


class ParseResponseInvalid(ResponseInvalid): ...


@dataclass(frozen=True)
class ParsedPage:
    number: int
    text: str


@dataclass(frozen=True)
class ParsedDocument:
    source_digest: str
    pages: tuple[ParsedPage, ...]


def valid_source(source: bytes, media_type: str, accepted: frozenset[str] = MEDIA_TYPES) -> None:
    if not isinstance(source, bytes) or not 0 < len(source) <= MAX_BYTES:
        raise ValueError(f"{MODULE}: source: invalid byte size")
    if media_type not in accepted:
        raise ValueError(f"{MODULE}: media_type: unsupported type")


def parsed_document(source: bytes, response: Mapping[str, Any]) -> ParsedDocument:
    entries = response.get("pages")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_PAGES:
        raise ParseResponseInvalid(f"{MODULE}: pages: must contain 1 to {MAX_PAGES} entries")
    pages: list[ParsedPage] = []
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict) or type(entry.get("number")) is not int:
            raise ParseResponseInvalid(f"{MODULE}: page: must have an integer number")
        value = entry.get("text")
        if entry["number"] != number or not isinstance(value, str) or len(value) > MAX_PAGE_CHARS:
            raise ParseResponseInvalid(f"{MODULE}: page: invalid number or text")
        pages.append(ParsedPage(number, value))
    return ParsedDocument(digest_of_bytes(source), tuple(pages))
