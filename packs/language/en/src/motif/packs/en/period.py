import re
from types import MappingProxyType

from motif.agent.contracts import ParsedPeriod
from motif.packs.en import number
from motif.packs.en._shared.digits import ascii_digits
from motif.packs.en._shared.limits import value_text

MODULE = "packs/en/period.py"
HALF_YEAR_MONTHS = 6
UNITS = MappingProxyType(
    {
        "year": ("years", 1),
        "month": ("months", 1),
        "week": ("days", 7),
        "fortnight": ("days", 14),
        "day": ("days", 1),
    }
)
TOKEN = re.compile(r"[^\s,]+(?:,[0-9][^\s,]*)*|,")
UNIT = re.compile(rf"(?P<unit>{'|'.join(UNITS)})s?", re.IGNORECASE)
ARTICLES = frozenset({"a", "an", "one"})
HALF_BEFORE = (("half", "a"), ("half", "an"))
AND_A_HALF = ("and", "a", "half")


def _count(text: str, whole: str) -> int:
    if text.lower() in ARTICLES:
        return 1
    try:
        reading = number.parse(text)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {whole!r} has no count in {text!r}") from None
    value = reading.value
    if not reading.exact:
        raise ValueError(f"{MODULE}: text: {whole!r} needs an exact count, not {text!r}")
    if value != value.to_integral_value() or value < 0:
        raise ValueError(f"{MODULE}: text: {whole!r} needs whole counts, not {text!r}")
    return int(value)


def _separated(words: list[str], index: int) -> int:
    if words[index] == ",":
        index += 1
    if index < len(words) and words[index] == "and":
        index += 1
    return index


def _part(text: str, tokens: list[re.Match[str]], first: int, unit: int) -> tuple[int, bool]:
    words = tuple(token.group().lower() for token in tokens[first:unit])
    if words in HALF_BEFORE:
        return 0, True
    if len(words) > len(AND_A_HALF) and words[-len(AND_A_HALF) :] == AND_A_HALF:
        count = text[tokens[first].start() : tokens[unit - len(AND_A_HALF) - 1].end()]
        return _count(count, text), True
    return _count(text[tokens[first].start() : tokens[unit - 1].end()], text), False


def _half_year(text: str, unit: str, seen: set[str]) -> int:
    if unit != "year":
        raise ValueError(f"{MODULE}: text: {text!r} has a half that is not a year")
    if "month" in seen:
        raise ValueError(f"{MODULE}: text: {text!r} gives months twice")
    seen.add("month")
    return HALF_YEAR_MONTHS


def parse(text: str) -> ParsedPeriod:
    """Read the whole text as a length of time. Weeks are seven days and fortnights fourteen."""
    text = value_text(MODULE, "text", text)
    text = ascii_digits(text)
    tokens = list(TOKEN.finditer(text))
    words = [token.group().lower() for token in tokens]
    totals = {"years": 0, "months": 0, "days": 0}
    seen: set[str] = set()
    index = 0
    while index < len(tokens):
        first = _separated(words, index) if seen else index
        index = first
        found = None
        while index < len(tokens) and found is None:
            found = UNIT.fullmatch(words[index])
            index += 1
        if found is None or index - 1 == first:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        unit = found.group("unit")
        count, half = _part(text, tokens, first, index - 1)
        if tuple(words[index : index + len(AND_A_HALF)]) == AND_A_HALF:
            index, half = index + len(AND_A_HALF), True
        if unit in seen:
            raise ValueError(f"{MODULE}: text: {text!r} gives {unit}s twice")
        seen.add(unit)
        if half:
            totals["months"] += _half_year(text, unit, seen)
        field, size = UNITS[unit]
        totals[field] += count * size
    if not seen:
        raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
