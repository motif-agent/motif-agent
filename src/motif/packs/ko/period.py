import re
from collections.abc import Iterator

from motif.agent.contracts import ParsedPeriod
from motif.packs.ko import number

MODULE = "packs/ko/period.py"
MAX_LENGTH = 100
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


type Part = tuple[str, str, int]
WORD = re.compile(rf"\s*(?P<word>{'|'.join(DAY_WORDS)})\s*")
UNIT_SPELLINGS = sorted(UNITS, key=len, reverse=True)


def _parts_at(text: str, position: int) -> Iterator[tuple[Part, int]]:
    word = WORD.match(text, position)
    if word is not None:
        yield ("일", "days", DAY_WORDS[word.group("word")]), word.end()
    for at in range(position + 1, len(text)):
        for spelling in UNIT_SPELLINGS:
            if not text.startswith(spelling, at):
                continue
            count = text[position:at].strip()
            try:
                value = number.parse(count).value if count else None
            except ValueError:
                continue
            if value is None or value != value.to_integral_value() or value < 0:
                continue
            unit, field, size = UNITS[spelling]
            end = at + len(spelling)
            yield (unit, field, int(value) * size), end + len(text[end:]) - len(text[end:].lstrip())


def _readings(text: str, position: int, seen: frozenset[str]) -> Iterator[list[Part]]:
    if position >= len(text.rstrip()):
        yield []
    for part, end in _parts_at(text, position):
        if part[0] in seen:
            continue
        for rest in _readings(text, end, seen | {part[0]}):
            yield [part, *rest]


def _explain(text: str) -> None:
    seen: set[str] = set()
    position = 0
    while position < len(text.rstrip()):
        part = PART.match(text, position)
        if part is None:
            break
        if part.group("word") is None:
            unit = UNITS[part.group("unit")][0]
            _count(part.group("count"), text)
        else:
            unit = "일"
        if unit in seen:
            raise ValueError(f"{MODULE}: text: {text!r} gives {unit} twice")
        seen.add(unit)
        position = part.end()
    raise ValueError(f"{MODULE}: text: {text!r} is not a length of time")


def parse(text: str) -> ParsedPeriod:
    """Read the whole text as a length of time. Weeks count as seven days each."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"{MODULE}: text: longer than {MAX_LENGTH} characters")
    start = len(text) - len(text.lstrip())
    reading = next(_readings(text, start, frozenset()), None) if text.strip() else None
    if not reading:
        _explain(text)
    totals = {"years": 0, "months": 0, "days": 0}
    for _, field, count in reading or ():
        totals[field] += count
    end = len(text.rstrip())
    return ParsedPeriod(
        totals["years"], totals["months"], totals["days"], text[start:end], start, end
    )


__all__ = ["parse"]
