"""Chinese lengths of time: ``三个月``, ``一年两个月``, ``两周``, ``一年半``."""

import re

from motif.agent.contracts import ParsedPeriod
from motif.packs.zh import number

MODULE = "packs/zh/period.py"
# unit -> (the unit it means, field, count per unit). 月 alone is a month of the year (三月 is
# March), so a number of months needs 个.
UNITS = {
    "个月": ("月", "months", 1),
    "個月": ("月", "months", 1),
    "个星期": ("周", "days", 7),
    "個星期": ("周", "days", 7),
    "星期": ("周", "days", 7),
    "周": ("周", "days", 7),
    "週": ("周", "days", 7),
    "年": ("年", "years", 1),
    "天": ("天", "days", 1),
    "日": ("天", "days", 1),
}
PART = re.compile(
    rf"\s*(?:(?P<half_year>半年)|(?P<count>.+?)\s*(?P<unit>{'|'.join(UNITS)})(?P<half>半)?)\s*"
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
    """Read the whole text as a length of time. A week is seven days; 一年半 is 1 year 6 months."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    totals = {"years": 0, "months": 0, "days": 0}
    seen: set[str] = set()
    position = 0
    while position < len(text.rstrip()):
        part = PART.match(text, position)
        if part is None:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        if part.group("half_year") is not None:
            unit, field, count = "月", "months", 6
        else:
            unit, field, size = UNITS[part.group("unit")]
            count = _count(part.group("count"), text) * size
            if part.group("half") is not None:
                if unit != "年" or "月" in seen:
                    raise ValueError(f"{MODULE}: text: {text!r} has a half that is not a year")
                seen.add("月")
                totals["months"] += 6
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
