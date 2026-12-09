from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.ko import hangul, number, period, quantity


async def parse_number(text: str) -> dict[str, Any]:
    """Read Korean text as one number, such as 삼억 오천만 or 3억 5천만. The value is text."""
    return json_object(number.parse(text))


async def extract_numbers(text: str) -> list[dict[str, Any]]:
    """Find the numbers in Korean text, with their positions. Values are text."""
    return [json_value(found) for found in number.extract(text)]


async def parse_period(text: str) -> dict[str, Any]:
    """Read Korean text as a length of time, such as 1년 2개월 or 두 달, as ISO 8601."""
    return json_object(period.parse(text))


async def parse_quantity(text: str) -> dict[str, Any]:
    """Read Korean text as an amount with a unit, such as 2.5킬로, as a UCUM unit code."""
    return json_object(quantity.parse(text))


async def decompose_hangul(text: str, *, initials: bool = False) -> str:
    """Split Hangul syllables into letters; with initials, keep only each first consonant."""
    return hangul.decompose(text, initials=initials)


async def compose_hangul(text: str) -> str:
    """Join Hangul letters into syllables."""
    return hangul.compose(text)
