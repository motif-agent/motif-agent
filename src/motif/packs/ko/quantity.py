"""Korean measured amounts: ``2.5킬로``, ``30제곱미터``, ``500밀리리터``, ``삼십 퍼센트``."""

from motif.agent.contracts import ParsedQuantity
from motif.packs.ko import number

MODULE = "packs/ko/quantity.py"
# written unit -> UCUM code. Longer spellings are tried first.
UNITS = {
    "킬로그램": "kg",
    "킬로": "kg",
    "kg": "kg",
    "그램": "g",
    "g": "g",
    "밀리그램": "mg",
    "mg": "mg",
    "톤": "t",
    "킬로미터": "km",
    "km": "km",
    "센티미터": "cm",
    "센티": "cm",
    "cm": "cm",
    "밀리미터": "mm",
    "mm": "mm",
    "미터": "m",
    "m": "m",
    "제곱미터": "m2",
    "㎡": "m2",
    "m²": "m2",
    "m2": "m2",
    "밀리리터": "mL",
    "ml": "mL",
    "mL": "mL",
    "리터": "L",
    "L": "L",
    "l": "L",
    "퍼센트": "%",
    "프로": "%",
    "%": "%",
}
SPELLINGS = sorted(UNITS, key=len, reverse=True)


def parse(text: str) -> ParsedQuantity:
    """Read the whole text as a number followed by a unit of measure."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    body = text.strip()
    spelling = next((unit for unit in SPELLINGS if body.endswith(unit)), None)
    if spelling is None:
        raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
    count = body[: -len(spelling)]
    if not count.strip() or (count[-1:].isascii() and count[-1:].isalpha()):
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}")
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}") from None
    start = len(text) - len(text.lstrip())
    return ParsedQuantity(
        reading.value, UNITS[spelling], reading.exact, body, start, start + len(body)
    )


__all__ = ["parse"]
