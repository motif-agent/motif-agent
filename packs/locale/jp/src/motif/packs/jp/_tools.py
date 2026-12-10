from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.jp import identifier, phone, postal


async def validate_identifier(value: str, kind: identifier.Kind) -> dict[str, Any]:
    """Check a Japanese individual (12 digits) or corporate (13 digits) number's check digit."""
    return json_object(identifier.validate(value, kind))


async def detect_identifiers(text: str) -> list[dict[str, Any]]:
    """Find Japanese individual and corporate numbers in text, with their checks and positions."""
    return [json_value(found) for found in identifier.detect(text)]


async def mask_identifier(value: str, kind: identifier.Kind) -> str:
    """Hide all but the last four digits of a Japanese individual or corporate number."""
    return identifier.mask(value, kind)


async def validate_phone(text: str) -> dict[str, Any]:
    """Check a Japanese telephone number and give it in E.164, such as +819012345678."""
    return json_object(phone.validate(text))


async def parse_phone(text: str) -> dict[str, Any]:
    """Read a Japanese telephone number: its kind, E.164 value and hyphenated national form."""
    return json_object(phone.parse(text))


async def format_phone(text: str) -> str:
    """Give a Japanese telephone number in its hyphenated form, such as 090-1234-5678."""
    return phone.format(text)


async def validate_postal(text: str) -> dict[str, Any]:
    """Check a Japanese postal code and give it as NNN-NNNN, such as 100-8994."""
    return json_object(postal.validate(text))


async def detect_postal(text: str) -> list[dict[str, Any]]:
    """Find Japanese postal codes written after 〒 or 郵便番号, with their positions."""
    return [json_value(found) for found in postal.detect(text)]
