"""Chinese measured amounts: ``2.5公斤``, ``30平方米``, ``500毫升``, ``百分之三十``."""

from motif.agent.contracts import ParsedQuantity
from motif.packs.zh import number

MODULE = "packs/zh/quantity.py"
PERCENT = "百分之"
# written unit -> UCUM code. 斤 and 两 are left out: their size differs between places.
UNITS = {
    "公斤": "kg",
    "千克": "kg",
    "kg": "kg",
    "毫克": "mg",
    "mg": "mg",
    "克": "g",
    "g": "g",
    "吨": "t",
    "噸": "t",
    "平方公里": "km2",
    "平方千米": "km2",
    "km2": "km2",
    "公里": "km",
    "千米": "km",
    "km": "km",
    "平方米": "m2",
    "平米": "m2",
    "㎡": "m2",
    "m2": "m2",
    "厘米": "cm",
    "cm": "cm",
    "毫米": "mm",
    "mm": "mm",
    "米": "m",
    "m": "m",
    "毫升": "mL",
    "ml": "mL",
    "mL": "mL",
    "升": "L",
    "L": "L",
    "%": "%",
    "％": "%",
}
SPELLINGS = sorted(UNITS, key=len, reverse=True)


def parse(text: str) -> ParsedQuantity:
    """Read the whole text as a number with a unit of measure, or as 百分之 and a number."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    body = text.strip()
    start = len(text) - len(text.lstrip())
    if body.startswith(PERCENT):
        count, unit = body[len(PERCENT) :], "%"
    else:
        spelling = next((unit for unit in SPELLINGS if body.endswith(unit)), None)
        if spelling is None:
            raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
        count, unit = body[: -len(spelling)], UNITS[spelling]
        if count[-1:].isascii() and count[-1:].isalpha():
            raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}")
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number in {count!r}") from None
    return ParsedQuantity(reading.value, unit, reading.exact, body, start, start + len(body))


__all__ = ["parse"]
