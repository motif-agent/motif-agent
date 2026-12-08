from typing import Any

from motif.packs.zh import number, period, quantity


async def parse_number(text: str) -> dict[str, Any]:
    """Read Chinese text as one number, such as 三亿五千万 or 3.5亿. The value is text."""
    return number.parse(text).to_dict()


async def extract_numbers(text: str) -> list[dict[str, Any]]:
    """Find the numbers in Chinese text, with their positions. Values are text."""
    return [found.to_dict() for found in number.extract(text)]


async def parse_period(text: str) -> dict[str, Any]:
    """Read Chinese text as a length of time, such as 一年两个月, as ISO 8601."""
    return period.parse(text).to_dict()


async def parse_quantity(text: str) -> dict[str, Any]:
    """Read Chinese text as an amount with a unit, such as 2.5公斤, as a UCUM unit code."""
    return quantity.parse(text).to_dict()
