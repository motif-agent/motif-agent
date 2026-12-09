import re
from dataclasses import dataclass, field
from types import MappingProxyType

from motif.agent.contracts import ParsedPeriod
from motif.packs.zh import number
from motif.packs.zh._shared.limits import value_text

MODULE = "packs/zh/period.py"
FIELDS = ("years", "months", "days")
HALF_YEAR_MONTHS = 6
HALF_MONTH_DAYS = 15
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
        "半年": (("月", "年"), "months", HALF_YEAR_MONTHS),
        "半个月": (("月", "天"), "days", HALF_MONTH_DAYS),
        "半個月": (("月", "天"), "days", HALF_MONTH_DAYS),
    }
)
MONTHS_PLUS_HALF = ("个半月", "個半月")
HALF_DAYS = ("半天", "半日")
HALF = "半"
LINK = "零"
UNIT = re.compile(
    "|".join(
        map(
            re.escape,
            sorted((*UNITS, *HALVES, *MONTHS_PLUS_HALF, *HALF_DAYS), key=len, reverse=True),
        )
    )
)


def _count(text: str, whole: str) -> int:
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


@dataclass
class _Tally:
    text: str
    seen: set[str] = field(default_factory=set)
    totals: dict[str, int] = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))

    def add(self, keys: tuple[str, ...], field: str, amount: int) -> None:
        for key in keys:
            if key in self.seen:
                raise ValueError(f"{MODULE}: text: {self.text!r} gives {key} twice")
            self.seen.add(key)
        self.totals[field] += amount


def _halved(tally: _Tally, spelling: str, count: str) -> None:
    if count:
        raise ValueError(f"{MODULE}: text: {tally.text!r} has a number before {spelling}")
    keys, field, amount = HALVES[spelling]
    tally.add(keys, field, amount)


def _months_plus_half(tally: _Tally, spelling: str, count: str) -> None:
    tally.add(("月",), "months", _count(count, tally.text))
    tally.add(("天",), "days", HALF_MONTH_DAYS)


def _half_days(tally: _Tally, spelling: str, count: str) -> None:
    raise ValueError(f"{MODULE}: text: {tally.text!r} has half a day; give whole days")


HALF_STEPS = MappingProxyType(
    {
        **dict.fromkeys(HALVES, _halved),
        **dict.fromkeys(MONTHS_PLUS_HALF, _months_plus_half),
        **dict.fromkeys(HALF_DAYS, _half_days),
    }
)


def _counted(tally: _Tally, spelling: str, count: str, *, halved: bool) -> None:
    key, field, size = UNITS[spelling]
    amount = _count(count, tally.text) * size
    if halved:
        if key != "年":
            raise ValueError(f"{MODULE}: text: {tally.text!r} has a half that is not a year")
        tally.add(("月",), "months", HALF_YEAR_MONTHS)
    tally.add((key,), field, amount)


def parse(text: str) -> ParsedPeriod:
    """A week is seven days and half a month fifteen; 一年半 is one year and six months."""
    text = value_text(MODULE, "text", text)
    tally = _Tally(text)
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    position = start
    while position < end:
        unit = UNIT.search(text, position, end)
        if unit is None:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        count = text[position : unit.start()].strip()
        if tally.seen and count.startswith(LINK) and len(count) > 1:
            count = count[len(LINK) :]
        spelling, position = unit.group(), unit.end()
        if spelling in HALF_STEPS:
            HALF_STEPS[spelling](tally, spelling, count)
            continue
        halved = text.startswith(HALF, position) and UNIT.match(text, position, end) is None
        _counted(tally, spelling, count, halved=halved)
        position += len(HALF) if halved else 0
    if not tally.seen:
        raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
    totals = tally.totals
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
