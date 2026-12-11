"""Japanese lengths of time for ``period.parse``, such as ``1年半`` or ``3ヶ月間``."""

import re
from dataclasses import dataclass, field
from types import MappingProxyType

from motif.agent.contracts import ParsedPeriod
from motif.packs.ja import number
from motif.packs.ja._shared.counts import whole_count
from motif.packs.ja._shared.limits import value_text
from motif.packs.ja._shared.text import one_of

MODULE = "packs/ja/period.py"
FIELDS = ("years", "months", "days")
HALF_YEAR_MONTHS = 6
HALF_MONTH_DAYS = 15
MONTH = ("月", "months", 1)
UNITS = MappingProxyType(
    {
        "年": ("年", "years", 1),
        **dict.fromkeys(("か月", "ヶ月", "カ月", "ケ月", "ヵ月", "箇月"), MONTH),
        "週": ("週", "days", 7),
        "日": ("日", "days", 1),
    }
)
HALVES = MappingProxyType(
    {
        "半年": (("月", "年"), "months", HALF_YEAR_MONTHS),
        "半月": (("月", "日"), "days", HALF_MONTH_DAYS),
    }
)
HALF_PARTS = MappingProxyType(
    {"年": ("月", "months", HALF_YEAR_MONTHS), "月": ("日", "days", HALF_MONTH_DAYS)}
)
HALF_DAY = "半日"
HOURS = "時間"
HALF = "半"
SPAN = "間"
LINKS = ("と", "、")
APPROXIMATE_AFTER = ("くらい", "ぐらい", "ほど", "程度", "前後", "余り", "あまり", "余", "強", "弱")
UNIT = re.compile(one_of((*UNITS, *HALVES, HALF_DAY, HOURS)))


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


def _special(tally: _Tally, spelling: str, count: str) -> None:
    if spelling == HOURS:
        raise ValueError(f"{MODULE}: text: {tally.text!r} has hours; give years, months or days")
    if spelling == HALF_DAY:
        raise ValueError(f"{MODULE}: text: {tally.text!r} has half a day; give whole days")
    if count:
        raise ValueError(f"{MODULE}: text: {tally.text!r} has a number before {spelling}")
    keys, field, amount = HALVES[spelling]
    tally.add(keys, field, amount)


def _counted(tally: _Tally, spelling: str, count: str, *, halved: bool) -> None:
    key, field, size = UNITS[spelling]
    tally.add((key,), field, whole_count(MODULE, number.parse, count, tally.text) * size)
    if halved:
        if key not in HALF_PARTS:
            raise ValueError(
                f"{MODULE}: text: {tally.text!r} has a half that is not a year or month"
            )
        half_key, half_field, amount = HALF_PARTS[key]
        tally.add((half_key,), half_field, amount)


def _count(tally: _Tally, text: str) -> str:
    count = text.strip()
    for link in LINKS if tally.seen else ():
        if count.startswith(link):
            return count[len(link) :].strip()
    return count


def parse(text: str) -> ParsedPeriod:
    """A week is seven days and half a month fifteen; 1年半 is one year and six months."""
    text = value_text(MODULE, "text", text)
    tally = _Tally(text)
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    if text[start:end].endswith(APPROXIMATE_AFTER):
        raise ValueError(f"{MODULE}: text: {text!r} is approximate; give an exact length")
    position = start
    while position < end:
        unit = UNIT.search(text, position, end)
        if unit is None:
            raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")
        count = _count(tally, text[position : unit.start()])
        spelling, position = unit.group(), unit.end()
        if spelling not in UNITS:
            _special(tally, spelling, count)
            continue
        position += len(SPAN) if text.startswith(SPAN, position) else 0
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
