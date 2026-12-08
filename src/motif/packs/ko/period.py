"""Korean lengths of time: ``3개월``, ``1년 2개월``, ``두 달``, ``2주``."""

import re

from motif.agent.contracts import ParsedPeriod
from motif.packs.ko import number

MODULE = "packs/ko/period.py"
# unit -> (the unit it means, field, count per unit)
UNITS = {
    "개월": ("개월", "months", 1),
    "주일": ("주", "days", 7),
    "년": ("년", "years", 1),
    "해": ("년", "years", 1),
    "달": ("개월", "months", 1),
    "주": ("주", "days", 7),
    "일": ("일", "days", 1),
}
DAY_WORDS = {
    "하루": 1,
    "이틀": 2,
    "사흘": 3,
    "나흘": 4,
    "닷새": 5,
    "엿새": 6,
    "이레": 7,
    "여드레": 8,
    "아흐레": 9,
    "열흘": 10,
    "보름": 15,
}
PART = re.compile(
    rf"\s*(?:(?P<word>{'|'.join(DAY_WORDS)})|(?P<count>.+?)\s*(?P<unit>{'|'.join(UNITS)}))\s*"
)


def _count(text: str, whole: str) -> int:
    try:
        value = number.parse(text).value
    except ValueError:
        raise ValueError(f"{MODULE}: text: {whole!r} has no count in {text!r}") from None
    if value != value.to_integral_value() or value < 0:
        raise ValueError(f"{MODULE}: text: {whole!r} needs whole counts, not {text!r}")
    return int(value)


def parse(text: str) -> ParsedPeriod:
    """Read the whole text as a length of time. Weeks count as seven days each."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    totals = {"years": 0, "months": 0, "days": 0}
    seen: set[str] = set()
    position = 0
    while position < len(text.rstrip()):
        part = PART.match(text, position)
        if part is None:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        word = part.group("word")
        if word is not None:
            unit, field, count = "일", "days", DAY_WORDS[word]
        else:
            unit, field, size = UNITS[part.group("unit")]
            count = _count(part.group("count"), text) * size
        if unit in seen:
            raise ValueError(f"{MODULE}: text: {text!r} gives {unit} twice")
        seen.add(unit)
        totals[field] += count
        position = part.end()
    if not seen:
        raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
