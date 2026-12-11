from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.ja import number, period, quantity


async def parse_number(text: str) -> dict[str, Any]:
    """Read Japanese text as one number, such as 三億五千万 or 1億2000万. The value is text."""
    return json_object(number.parse(text))


async def extract_numbers(text: str) -> list[dict[str, Any]]:
    """Find the numbers in Japanese text, with their positions. Values are text."""
    return [json_value(found) for found in number.extract(text)]


async def parse_period(text: str) -> dict[str, Any]:
    """Read Japanese text as a length of time, such as 1年3ヶ月 or 2週間, as ISO 8601."""
    return json_object(period.parse(text))


async def parse_quantity(text: str) -> dict[str, Any]:
    """Read Japanese text as an amount with a unit, such as 2.5キログラム, as a UCUM unit code."""
    return json_object(quantity.parse(text))
