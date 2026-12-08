import re
from types import MappingProxyType

from motif.agent.contracts import ParsedPeriod
from motif.packs.zh import number

MODULE = "packs/zh/period.py"
WEEK = ("周", "days", 7)
UNITS = MappingProxyType(
    {
        "个月": ("月", "months", 1),
        "個月": ("月", "months", 1),
        "个星期": WEEK,
        "個星期": WEEK,
        "星期": WEEK,
        "个礼拜": WEEK,
        "個禮拜": WEEK,
        "礼拜": WEEK,
        "禮拜": WEEK,
        "周": WEEK,
        "週": WEEK,
        "年": ("年", "years", 1),
        "天": ("天", "days", 1),
        "日": ("天", "days", 1),
    }
)
HALVES = MappingProxyType(
    {
        "半年": (("月", "年"), "months", 6),
        "半个月": (("月", "天"), "days", 15),
        "半個月": (("月", "天"), "days", 15),
    }
)
MONTHS_AND_A_HALF = ("个半月", "個半月")
HALF_DAYS = ("半天", "半日")
HALF = "半"
LINK = "零"
UNIT = re.compile(
    "|".join(sorted((*UNITS, *HALVES, *MONTHS_AND_A_HALF, *HALF_DAYS), key=len, reverse=True))
)


def _count(text: str, whole: str) -> int:
    try:
        value = number.parse(text).value
    except ValueError:
        raise ValueError(f"{MODULE}: text: {whole!r} has no count in {text!r}") from None
    if value != value.to_integral_value() or value < 0:
        raise ValueError(f"{MODULE}: text: {whole!r} needs whole counts, not {text!r}")
    return int(value)


def _see(seen: set[str], keys: tuple[str, ...], text: str) -> None:
    for key in keys:
        if key in seen:
            raise ValueError(f"{MODULE}: text: {text!r} gives {key} twice")
        seen.add(key)


def parse(text: str) -> ParsedPeriod:
    """A week is seven days and half a month fifteen; 一年半 is one year and six months."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    totals = {"years": 0, "months": 0, "days": 0}
    seen: set[str] = set()
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    position = start
    while position < end:
        unit = UNIT.search(text, position, end)
        if unit is None:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        count = text[position : unit.start()].strip()
        if seen and count.startswith(LINK) and len(count) > 1:
            count = count[len(LINK) :]
        spelling, position = unit.group(), unit.end()
        if spelling in HALF_DAYS:
            raise ValueError(f"{MODULE}: text: {text!r} has half a day; give whole days")
        if spelling in HALVES:
            if count:
                raise ValueError(f"{MODULE}: text: {text!r} has a number before {spelling}")
            keys, field, amount = HALVES[spelling]
            _see(seen, keys, text)
            totals[field] += amount
            continue
        if spelling in MONTHS_AND_A_HALF:
            _see(seen, ("月", "天"), text)
            totals["months"] += _count(count, text)
            totals["days"] += 15
            continue
        key, field, size = UNITS[spelling]
        total = _count(count, text) * size
        if text.startswith(HALF, position) and UNIT.match(text, position, end) is None:
            if key != "年":
                raise ValueError(f"{MODULE}: text: {text!r} has a half that is not a year")
            _see(seen, ("月",), text)
            totals["months"] += 6
            position += len(HALF)
        _see(seen, (key,), text)
        totals[field] += total
    if not seen:
        raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
