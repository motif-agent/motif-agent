from typing import Any

from motif.packs.ko import hangul, number, period, quantity


async def parse_number(text: str) -> dict[str, Any]:
    """Read Korean text as one number, such as 삼억 오천만 or 3억 5천만. The value is text."""
    return number.parse(text).to_dict()


async def extract_numbers(text: str) -> list[dict[str, Any]]:
    """Find the numbers in Korean text, with their positions. Values are text."""
    return [found.to_dict() for found in number.extract(text)]


async def parse_period(text: str) -> dict[str, Any]:
    """Read Korean text as a length of time, such as 1년 2개월 or 두 달, as ISO 8601."""
    return period.parse(text).to_dict()


async def parse_quantity(text: str) -> dict[str, Any]:
    """Read Korean text as an amount with a unit, such as 2.5킬로, as a UCUM unit code."""
    return quantity.parse(text).to_dict()


async def decompose_hangul(text: str, *, initials: bool = False) -> str:
    """Split Hangul syllables into letters; with initials, keep only each first consonant."""
    return hangul.decompose(text, initials=initials)


async def compose_hangul(text: str) -> str:
    """Join Hangul letters into syllables."""
    return hangul.compose(text)
