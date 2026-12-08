import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from motif.agent.blocks.repository.provider import ResponseInvalid

MAX_BYTES = 4 * 1024 * 1024
MAX_PAGES = 100
MAX_PAGE_CHARS = 100000
MEDIA_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg"})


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
        raise ValueError("blocks/parse_document/service.py: source: invalid byte size")
    if media_type not in accepted:
        raise ValueError("blocks/parse_document/service.py: media_type: unsupported type")


def parsed_document(source: bytes, response: Mapping[str, Any]) -> ParsedDocument:
    entries = response.get("pages")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_PAGES:
        raise ParseResponseInvalid(
            "blocks/parse_document/service.py: pages: must contain 1 to 100 entries"
        )
    pages: list[ParsedPage] = []
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict) or type(entry.get("number")) is not int:
            raise ParseResponseInvalid(
                "blocks/parse_document/service.py: page: must have an integer number"
            )
        value = entry.get("text")
        if entry["number"] != number or not isinstance(value, str) or len(value) > MAX_PAGE_CHARS:
            raise ParseResponseInvalid(
                "blocks/parse_document/service.py: page: invalid number or text"
            )
        pages.append(ParsedPage(number, value))
    return ParsedDocument(hashlib.sha256(source).hexdigest(), tuple(pages))
