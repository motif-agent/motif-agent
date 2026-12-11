"""Korean quantities for ``quantity.parse``: a number and a unit word or symbol."""

import unicodedata
from types import MappingProxyType

from motif.agent.contracts import ParsedQuantity
from motif.packs.ko import number
from motif.packs.ko._shared.limits import value_text

MODULE = "packs/ko/quantity.py"
UNITS = MappingProxyType(
    {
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
        "제곱킬로미터": "km2",
        "km2": "km2",
        "제곱미터": "m2",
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
)
CASELESS = frozenset({"kg", "km", "cm", "km2"})
LONGEST = max(map(len, UNITS))


def _unit(spelling: str) -> str | None:
    folded = unicodedata.normalize("NFKC", spelling)
    if folded.lower() in CASELESS:
        folded = folded.lower()
    return UNITS.get(folded)


def _unit_suffix(body: str) -> tuple[str, str] | None:
    for size in range(min(LONGEST, len(body)), 0, -1):
        unit = _unit(body[-size:])
        if unit is not None:
            return body[-size:], unit
    return None


def parse(text: str) -> ParsedQuantity:
    """Symbols such as ㎏ count as their letters; kg, km, cm, km2 ignore case, mg, mm, ml do not."""
    text = value_text(MODULE, "text", text)
    body = text.strip()
    suffix = _unit_suffix(body)
    if suffix is None:
        raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
    spelling, unit = suffix
    count = body[: -len(spelling)]
    if not count.strip() or (count[-1:].isascii() and count[-1:].isalpha()):
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}")
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}") from None
    start = len(text) - len(text.lstrip())
    return ParsedQuantity(reading.value, unit, reading.exact, body, start, start + len(body))


__all__ = ["parse"]
