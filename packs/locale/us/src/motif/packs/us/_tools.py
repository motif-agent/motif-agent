from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.us import identifier, phone, postal, routing


async def validate_identifier(value: str, kind: identifier.Kind) -> dict[str, Any]:
    """Check a Social Security number (kind "social"), ITIN (kind "taxpayer") or EIN (kind
    "employer") against the ranges never issued; gives it hyphenated, as 123-45-6789."""
    return json_object(identifier.validate(value, kind))


async def detect_identifiers(text: str) -> list[dict[str, Any]]:
    """Find hyphenated Social Security numbers, ITINs and EINs in text."""
    return [json_value(found) for found in identifier.detect(text)]


async def mask_identifier(value: str, kind: identifier.Kind) -> str:
    """Hide all but the last four digits of an SSN, ITIN or EIN with *, as ***-**-6789."""
    return identifier.mask(value, kind)


async def validate_phone(text: str) -> dict[str, Any]:
    """Check a NANP telephone number, with or without +1, and give it as (202) 555-0123."""
    return json_object(phone.validate(text))


async def parse_phone(text: str) -> dict[str, Any]:
    """Read a NANP telephone number into its area code, exchange, line number and E.164
    value such as +12025550123."""
    return json_object(phone.parse(text))


async def format_phone(text: str, *, international: bool = False) -> str:
    """Give a NANP telephone number as (202) 555-0123, or with international set as
    +1 202-555-0123."""
    return phone.format(text, international=international)


async def validate_postal(value: str) -> dict[str, Any]:
    """Check a ZIP Code, 12345 or 12345-6789, and give it in that form."""
    return json_object(postal.validate(value))


async def validate_routing(value: str) -> dict[str, Any]:
    """Check a nine-digit ABA routing number's prefix and 3-7-1 check digit."""
    return json_object(routing.validate(value))
