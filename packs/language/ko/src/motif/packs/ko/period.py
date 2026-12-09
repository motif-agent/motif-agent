import re
from collections.abc import Iterator
from types import MappingProxyType

from motif.agent.contracts import ParsedPeriod
from motif.packs.ko import number

MODULE = "packs/ko/period.py"
MAX_LENGTH = 100
type Part = tuple[str, str, int]
UNITS: MappingProxyType[str, Part] = MappingProxyType(
    {
        "개월": ("개월", "months", 1),
        "주일": ("주", "days", 7),
        "년": ("년", "years", 1),
        "해": ("년", "years", 1),
        "달": ("개월", "months", 1),
        "주": ("주", "days", 7),
        "일": ("일", "days", 1),
    }
)
HALVES: MappingProxyType[str, Part] = MappingProxyType(
    {"년": ("개월", "months", 6), "개월": ("일", "days", 15)}
)
DAY_WORDS = MappingProxyType(
    {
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
)
WORDS: MappingProxyType[str, Part] = MappingProxyType(
    {
        **{word: ("일", "days", days) for word, days in DAY_WORDS.items()},
        "반년": ("개월", "months", 6),
    }
)
WORD_PATTERN = "|".join(map(re.escape, sorted(WORDS, key=len, reverse=True)))
PART = re.compile(
    rf"\s*(?:(?P<word>{WORD_PATTERN})|(?P<count>.+?)\s*(?P<unit>{'|'.join(UNITS)}))\s*"
)
WORD = re.compile(rf"\s*(?P<word>{WORD_PATTERN})\s*")
HALF = re.compile(r"반(?![가-힣])\s*")
DURATION = re.compile(r"(?:간|\s*동안)$")
UNIT_SPELLINGS = tuple(sorted(UNITS, key=len, reverse=True))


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


def _spaced(text: str, end: int) -> int:
    return end + len(text[end:]) - len(text[end:].lstrip())


def _parts_at(text: str, position: int) -> Iterator[tuple[tuple[Part, ...], int]]:
    word = WORD.match(text, position)
    if word is not None:
        yield (WORDS[word.group("word")],), word.end()
    for at in range(position + 1, len(text)):
        for spelling in UNIT_SPELLINGS:
            if not text.startswith(spelling, at):
                continue
            count = text[position:at].strip()
            try:
                reading = number.parse(count) if count else None
            except ValueError:
                continue
            if reading is None or not reading.exact:
                continue
            value = reading.value
            if value != value.to_integral_value() or value < 0:
                continue
            unit, field, size = UNITS[spelling]
            end = _spaced(text, at + len(spelling))
            part = (unit, field, int(value) * size)
            half = HALF.match(text, end)
            if half is not None and unit in HALVES:
                yield (part, HALVES[unit]), half.end()
            else:
                yield (part,), end


def _readings(text: str, position: int, seen: frozenset[str]) -> Iterator[list[Part]]:
    if position >= len(text.rstrip()):
        yield []
    for parts, end in _parts_at(text, position):
        units = [part[0] for part in parts]
        if seen.intersection(units):
            continue
        for rest in _readings(text, end, seen.union(units)):
            yield [*parts, *rest]


def _explain(text: str, whole: str) -> None:
    seen: set[str] = set()
    position = 0
    while position < len(text.rstrip()):
        part = PART.match(text, position)
        if part is None:
            break
        if part.group("word") is None:
            unit = UNITS[part.group("unit")][0]
            _count(part.group("count"), whole)
        else:
            unit = WORDS[part.group("word")][0]
        if unit in seen:
            raise ValueError(f"{MODULE}: text: {whole!r} gives {unit} twice")
        seen.add(unit)
        position = part.end()
        half = HALF.match(text, position)
        if half is not None and unit in HALVES:
            if HALVES[unit][0] in seen:
                raise ValueError(f"{MODULE}: text: {whole!r} gives {HALVES[unit][0]} twice")
            seen.add(HALVES[unit][0])
            position = half.end()
    raise ValueError(f"{MODULE}: text: {whole!r} is not a length of time")


def parse(text: str) -> ParsedPeriod:
    """Read the whole text as a length of time; weeks are 7 days, half a month is 15 days."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"{MODULE}: text: longer than {MAX_LENGTH} characters")
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    ending = DURATION.search(text, start, end)
    body = text[: end if ending is None else ending.start()]
    reading = next(_readings(body, start, frozenset()), None) if body.strip() else None
    if not reading:
        _explain(body, text)
    totals = {"years": 0, "months": 0, "days": 0}
    for _, field, count in reading or ():
        totals[field] += count
    if not any(totals.values()):
        raise ValueError(f"{MODULE}: text: {text!r} is a zero length of time; give a count above 0")
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
