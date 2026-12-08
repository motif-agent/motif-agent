from typing import Any

from motif.packs.en import number, period, quantity


async def parse_number(text: str) -> dict[str, Any]:
    """Read English text as one number, such as 'three hundred fifty million'. The value is text."""
    return number.parse(text).to_dict()


async def extract_numbers(text: str) -> list[dict[str, Any]]:
    """Find the numbers in English text, with their positions. Values are text."""
    return [found.to_dict() for found in number.extract(text)]


async def parse_period(text: str) -> dict[str, Any]:
    """Read English text as a length of time, such as '2 years and 3 months', as ISO 8601."""
    return period.parse(text).to_dict()


async def parse_quantity(text: str) -> dict[str, Any]:
    """Read English text as an amount with a unit, such as '2.5 kg', as a UCUM unit code."""
    return quantity.parse(text).to_dict()
