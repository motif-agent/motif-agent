from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.kr import identifier, phone


async def validate_identifier(value: str, kind: identifier.Kind) -> dict[str, Any]:
    """Check the format of a Korean resident, business or corporate registration number."""
    return json_object(identifier.validate(value, kind))


async def detect_identifiers(text: str) -> list[dict[str, Any]]:
    """Find hyphenated Korean resident, business and corporate numbers in text."""
    return [json_value(found) for found in identifier.detect(text)]


async def validate_phone(text: str) -> dict[str, Any]:
    """Check a Korean telephone number and give it in its hyphenated form."""
    return json_object(phone.validate(text))


async def normalize_phone(text: str) -> str:
    """Give a Korean telephone number in its hyphenated form, such as 010-1234-5678."""
    return phone.normalize(text)
