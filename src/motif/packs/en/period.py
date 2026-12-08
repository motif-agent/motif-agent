"""English lengths of time: ``2 years and 3 months``, ``three weeks``, ``a fortnight``."""

import re

from motif.agent.contracts import ParsedPeriod
from motif.packs.en import number

MODULE = "packs/en/period.py"
# unit -> (field, count per unit)
UNITS = {
    "year": ("years", 1),
    "month": ("months", 1),
    "week": ("days", 7),
    "fortnight": ("days", 14),
    "day": ("days", 1),
}
PART = re.compile(rf"(?P<count>\S.*?)\s+(?P<unit>{'|'.join(UNITS)})s?\b", re.IGNORECASE)
SEPARATOR = re.compile(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s+", re.IGNORECASE)
ARTICLES = frozenset({"a", "an", "one"})


def _count(text: str, whole: str) -> int:
    if text.lower() in ARTICLES:
        return 1
    try:
        value = number.parse(text).value
    except ValueError:
        raise ValueError(f"{MODULE}: text: {whole!r} has no count in {text!r}") from None
    if value != value.to_integral_value() or value < 0:
        raise ValueError(f"{MODULE}: text: {whole!r} needs whole counts, not {text!r}")
    return int(value)


def parse(text: str) -> ParsedPeriod:
    """Read the whole text as a length of time. Weeks are seven days and fortnights fourteen."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    totals = {"years": 0, "months": 0, "days": 0}
    seen: set[str] = set()
    position = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    while position < end:
        if seen:
            separator = SEPARATOR.match(text, position)
            position = end if separator is None else separator.end()
        part = PART.match(text, position, end)
        if part is None:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        unit = part.group("unit").lower()
        field, size = UNITS[unit]
        if unit in seen:
            raise ValueError(f"{MODULE}: text: {text!r} gives {unit}s twice")
        seen.add(unit)
        totals[field] += _count(part.group("count"), text) * size
        position = part.end()
    if not seen:
        raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
    start = len(text) - len(text.lstrip())
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
