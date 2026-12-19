"""A PDF's document information: text fields, dates, page count and whether it was encrypted."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

from pypdf import PdfReader
from pypdf.generic import DictionaryObject, TextStringObject

from tystio.packs.pdf import _reader

MODULE = "packs/pdf/metadata.py"
MAX_INFO_CHARS = 4096
MAX_DATE_CHARS = 64
DATE = re.compile(
    r"(?:D:)?(?P<year>[0-9]{4})(?P<month>[0-9]{2})?(?P<day>[0-9]{2})?"
    r"(?P<hour>[0-9]{2})?(?P<minute>[0-9]{2})?(?P<second>[0-9]{2})?"
    r"(?:(?P<utc>Z)(?:00'?(?:00'?)?)?|(?P<sign>[+-])(?P<zone_hour>[0-9]{2})'?"
    r"(?:(?P<zone_minute>[0-9]{2})'?)?)?"
)


@dataclass(frozen=True)
class Metadata:
    title: str | None
    author: str | None
    subject: str | None
    keywords: str | None
    creator: str | None
    producer: str | None
    created: datetime | None
    modified: datetime | None
    pages: int
    encrypted: bool


def _zone(match: re.Match[str]) -> timezone | None:
    if match["utc"]:
        return UTC
    if not match["sign"]:
        return None
    offset = timedelta(hours=int(match["zone_hour"]), minutes=int(match["zone_minute"] or 0))
    return timezone(-offset if match["sign"] == "-" else offset)


def _moment(value: str | None) -> datetime | None:
    """A PDF date (``D:YYYYMMDDHHmmSS+HH'mm'``); naive without an offset, ``None`` if unreadable."""
    text = None if value is None or len(value) > MAX_DATE_CHARS else value.strip()
    match = None if text is None else DATE.fullmatch(text)
    if match is None:
        return None
    parts = zip(("month", "day", "hour", "minute", "second"), (1, 1, 0, 0, 0), strict=True)
    month, day, hour, minute, second = (int(match[name] or start) for name, start in parts)
    try:
        return datetime(int(match["year"]), month, day, hour, minute, second, tzinfo=_zone(match))
    except ValueError:
        return None


def _text(info: DictionaryObject | None, key: str) -> str | None:
    value = _reader.resolved(info.get(key)) if info is not None else None
    if not isinstance(value, TextStringObject):
        return None
    if len(value) > MAX_INFO_CHARS:
        raise _reader.PdfRefused(f"{MODULE}: {key[1:]}: more than {MAX_INFO_CHARS} characters")
    return str(value)


def _metadata(reader: PdfReader) -> Metadata:
    found = _reader.resolved(reader.trailer.get("/Info"))
    info = found if isinstance(found, DictionaryObject) else None
    return Metadata(
        title=_text(info, "/Title"),
        author=_text(info, "/Author"),
        subject=_text(info, "/Subject"),
        keywords=_text(info, "/Keywords"),
        creator=_text(info, "/Creator"),
        producer=_text(info, "/Producer"),
        created=_moment(_text(info, "/CreationDate")),
        modified=_moment(_text(info, "/ModDate")),
        pages=len(reader.pages),
        encrypted=reader.is_encrypted,
    )


def extract(data: bytes, *, password: str | None = None) -> Metadata:
    """Values that are missing or not text are ``None``; the XMP stream is not read."""
    return _reader.read(data, _metadata, password=password)


__all__ = ["Metadata", "extract"]
