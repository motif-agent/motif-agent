from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.cn import identifier, phone, postal


async def validate_identifier(value: str, kind: identifier.Kind) -> dict[str, Any]:
    """Check a Chinese resident ID number (kind "resident", 18 characters ending in a digit or X)
    or unified social credit code (kind "credit"); gives the number without separators."""
    return json_object(identifier.validate(value, kind))


async def detect_identifiers(text: str) -> list[dict[str, Any]]:
    """Find 18-character Chinese resident ID numbers and unified social credit codes in text."""
    return [json_value(found) for found in identifier.detect(text)]


async def mask_identifier(value: str, kind: identifier.Kind) -> str:
    """Hide all but the last four characters of a resident ID number or credit code with *."""
    return identifier.mask(value, kind)


async def validate_phone(text: str) -> dict[str, Any]:
    """Check a Chinese mobile or landline number and give it in its domestic form."""
    return json_object(phone.validate(text))


async def parse_phone(text: str) -> dict[str, Any]:
    """Read a Chinese telephone number into its kind (mobile or landline), area code with
    its leading 0 (null for mobile numbers), subscriber number and E.164 value such as
    +8613812345678."""
    return json_object(phone.parse(text))


async def format_phone(text: str, *, international: bool = False) -> str:
    """Give a Chinese telephone number as 138 1234 5678 or 010 1234 5678, or with international
    set as +86 138 1234 5678 or +86 10 1234 5678."""
    return phone.format(text, international=international)


async def validate_postal(value: str) -> dict[str, Any]:
    """Check a six-digit Chinese postal code such as 100000."""
    return json_object(postal.validate(value))
