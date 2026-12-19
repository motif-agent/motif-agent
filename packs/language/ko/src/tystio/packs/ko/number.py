"""Korean numbers for ``number.parse`` and ``number.extract``: digits, Sino-Korean, native."""

import re
from dataclasses import dataclass
from decimal import Decimal, localcontext

from tystio.agent.contracts import ParsedNumber
from tystio.agent.contracts.number import PRECISION, WINDOW, normalize, search
from tystio.packs._shared.digits import ascii_digits
from tystio.packs._shared.limits import running_text, value_text
from tystio.packs._shared.text import one_of
from tystio.packs.ko._number_native import counted_natives, native
from tystio.packs.ko._number_sino import (
    BIG_UNITS,
    DIGITS,
    SINO,
    SMALL_UNITS,
    Prefixes,
    prefixes,
    read,
    value_of,
)

MODULE = "packs/ko/number.py"
ORDINAL_MARK = "제"
ORDINAL_WINDOW = 3
POINT = "점"
SPOKEN_MINUS = "마이너스"
BELOW_ZERO = "영하"
SPOKEN_NEGATIVES = (SPOKEN_MINUS, BELOW_ZERO)
SIGNS = ("-", "−")
NEGATIVE = (*SPOKEN_NEGATIVES, *SIGNS)
APPROXIMATE = ("약", "대략", "대충", "얼추")
APPROXIMATE_BEFORE_COUNTER = "여"
APPROXIMATE_AFTER_COUNTER = ("가량", "정도", "쯤", "남짓", "안팎")
APPROXIMATE_AFTER = (APPROXIMATE_BEFORE_COUNTER, *APPROXIMATE_AFTER_COUNTER)
APPROXIMATE_AFTER_SPACE = ("정도", "남짓", "안팎")
CURRENCIES = ("원", "달러")
SINO_COUNTERS = (
    *CURRENCIES,
    "명",
    "개",
    "건",
    "대",
    "장",
    "권",
    "회",
    "번",
    "주",
    "세대",
    "가구",
    "년",
    POINT,
)
SINO_COUNTERS_UNSPACED = frozenset({*CURRENCIES, "명", "개", "건", "가구"})
SPACED_DIGIT_JOINERS = (*CURRENCIES, *APPROXIMATE_AFTER_SPACE)
PARTICLES = (
    *"은는이가을를에의도로와과씩만",
    "으로",
    "부터",
    "까지",
    "만큼",
    "보다",
    "밖에",
    "마다",
)
COPULAS = ("인", "입니다")
WORD_ENDINGS = (*PARTICLES, *COPULAS, "짜리", "대", *APPROXIMATE_AFTER)
UNITS_READ_ALONE = frozenset("십백천만")
SPACED_COUNTER_UNITS = frozenset("조경")
SPOKEN_SIGN = re.compile(rf"(?<![가-힣A-Za-z0-9])(?:{one_of(SPOKEN_NEGATIVES)})\s?$")
HANGUL = re.compile("[가-힣]")
START = re.compile(rf"(?<![0-9.,])[0-9]|(?<![가-힣0-9])[{SINO}]")
COUNTER = re.compile(one_of(SINO_COUNTERS))
VAGUE_TAIL = re.compile(rf"\s?(?:수|몇)[{''.join(SMALL_UNITS)}]")


def _approximate_before(before: str) -> bool:
    return any(
        before.endswith(word) and not before[: -len(word)][-1:].isalnum() for word in APPROXIMATE
    )


def _sino(text: str) -> Decimal:
    reading = read(text)
    if isinstance(reading, str):
        raise ValueError(f"{MODULE}: text: {text!r} {reading}")
    return reading


def _spoken_decimal(body: str, text: str) -> Decimal:
    whole, _, fraction = body.partition(POINT)
    if not whole.strip() or not fraction or any(digit not in DIGITS for digit in fraction):
        raise ValueError(f"{MODULE}: text: {text!r} needs digits such as 삼점일사 around 점")
    integer = _sino(whole.strip())
    if integer != integer.to_integral_value():
        raise ValueError(f"{MODULE}: text: {text!r} needs a whole number before 점")
    return integer + Decimal("0." + "".join(str(DIGITS[digit]) for digit in fraction))


def _without_suffix(body: str) -> str | None:
    for word in APPROXIMATE_AFTER:
        rest = body[: -len(word)]
        if body.endswith(word) and rest.strip():
            if not rest[-1].isspace():
                return rest
            if word in APPROXIMATE_AFTER_SPACE and not rest[-2:-1].isspace():
                return rest.rstrip()
    return None


def _read(text: str) -> tuple[Decimal, bool]:
    body = text.strip()
    exact = True
    for word in APPROXIMATE:
        if body.startswith(word) and body != word:
            body, exact = body[len(word) :].lstrip(), False
            break
    trimmed = _without_suffix(body)
    if trimmed is not None:
        body, exact = trimmed, False
    sign = Decimal(1)
    for word in NEGATIVE:
        if body.startswith(word) and body != word:
            body, sign = body[len(word) :].lstrip(), Decimal(-1)
            break
    if not body:
        raise ValueError(f"{MODULE}: text: {text!r} has no number")
    whole_native = native(body)
    if whole_native is not None:
        value = Decimal(whole_native)
    elif POINT in body:
        value = _spoken_decimal(body, text)
    else:
        value = _sino(body)
    return normalize(sign * value), exact


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; ``약`` before or ``여`` after makes it inexact."""
    text = value_text(MODULE, "text", text)
    text = ascii_digits(text)
    with localcontext(prec=PRECISION):
        value, exact = _read(text)
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return ParsedNumber(value, exact, text[start:end], start, end)


def _word_ends(text: str, end: int) -> bool:
    following = text[end : end + 1]
    return not HANGUL.fullmatch(following) or text.startswith(WORD_ENDINGS, end)


@dataclass(frozen=True)
class _Counter:
    word: str
    end: int
    spaced: bool
    approximate: bool


def _counter_at(text: str, end: int) -> _Counter | None:
    position = end
    approximate = text.startswith(APPROXIMATE_BEFORE_COUNTER, position)
    position += approximate
    spaced = text[position : position + 1].isspace()
    position += spaced
    counter = COUNTER.match(text, position)
    if counter is None:
        return None
    return _Counter(counter.group(), counter.end(), spaced, approximate)


def _hangul_counted(text: str, end: int, *, single: bool, last: str) -> bool:
    found = _counter_at(text, end)
    if found is None or _point_between_digits(text, found):
        return False
    loose = single or last in SPACED_COUNTER_UNITS or found.word not in SINO_COUNTERS_UNSPACED
    return (found.spaced or found.approximate or not loose) and _word_ends(text, found.end)


def _point_between_digits(text: str, found: _Counter) -> bool:
    """점 followed by a digit word reads a spoken decimal such as 삼 점 오, not a counter."""
    if found.word != POINT:
        return False
    following = text[found.end :].lstrip()[:1]
    return following in DIGITS


def _approximate_after(text: str, end: int) -> bool:
    if text.startswith(APPROXIMATE_AFTER, end):
        return True
    if text[end : end + 1].isspace() and text.startswith(APPROXIMATE_AFTER_SPACE, end + 1):
        return True
    if not HANGUL.match(text, end) and not HANGUL.match(text, end + 1):
        return False
    found = _counter_at(text, end)
    if found is None:
        return False
    after = found.end
    return text.startswith(APPROXIMATE_AFTER_COUNTER, after) or (
        text[after : after + 1].isspace() and text.startswith(APPROXIMATE_AFTER_SPACE, after + 1)
    )


def _apart(text: str, start: int, last: re.Match[str]) -> bool:
    """Digits after a space start another number before a word that is not 원, 달러 or 정도."""
    if last.lastgroup != "arabic" or last.start() == start:
        return False
    end = last.end()
    word = end + text[end : end + 1].isspace()
    if not text[last.start() - 1].isspace() or text.startswith(SPACED_DIGIT_JOINERS, word):
        return False
    if word == end and COUNTER.match(text, end) is None and text.startswith(WORD_ENDINGS, end):
        return False
    return HANGUL.match(text, word) is not None


def _digits_end(text: str, end: int, last: re.Match[str]) -> bool:
    if last.group() in DIGITS:
        return False
    following = text[end : end + 1]
    joined = text.startswith(WORD_ENDINGS, end) or COUNTER.match(text, end) is not None
    if (following.isdigit() or following in SMALL_UNITS or following in BIG_UNITS) and not joined:
        return False
    return last.lastgroup == "arabic" or joined or not HANGUL.fullmatch(following)


def _sign_start(text: str, start: int) -> int:
    before = text[max(0, start - 2) : start]
    if before.endswith(SIGNS):
        guard = before[:-1]
        return start if guard.isalnum() or guard in (".", ",") else start - 1
    if not any(word[-1] in before for word in SPOKEN_NEGATIVES):
        return start
    spoken = search(SPOKEN_SIGN, text, start)
    return start if spoken is None else spoken.start()


def _numbered(text: str, start: int) -> bool:
    """True after 제 and at most one space, unless 제 ends a longer Hangul word."""
    before = text[max(0, start - ORDINAL_WINDOW) : start]
    if ORDINAL_MARK not in before:
        return False
    if before[-1:].isspace():
        before = before[:-1]
    return before.endswith(ORDINAL_MARK) and not HANGUL.fullmatch(before[-2:-1])


def _reading(text: str, start: int, found: Prefixes) -> ParsedNumber | None:
    hangul_only = not text[start].isdigit()
    for count in range(len(found), 0, -1):
        last, state = found[count - 1]
        end = last.end()
        single = count == 1
        if hangul_only:
            if single and last.group() not in UNITS_READ_ALONE:
                continue
            if not _hangul_counted(text, end, single=single, last=last.group()):
                continue
        elif _apart(text, start, last) or not _digits_end(text, end, last):
            continue
        if VAGUE_TAIL.match(text, end):
            return None
        begin = _sign_start(text, start)
        value = value_of(state) if begin == start else -value_of(state)
        before = text[max(0, begin - WINDOW) : begin].rstrip()
        exact = not _approximate_before(before) and not _approximate_after(text, end)
        return ParsedNumber(normalize(value), exact, text[begin:end], begin, end)
    return None


def _natives(text: str) -> list[ParsedNumber]:
    found = []
    for match in counted_natives(text):
        if not _word_ends(text, match.end()):
            continue
        word = match.group("word")
        start, end = match.start(), match.start() + len(word)
        before = text[max(0, start - WINDOW) : start].rstrip()
        exact = not _approximate_before(before) and not _approximate_after(text, end)
        found.append(ParsedNumber(Decimal(native(word) or 0), exact, word, start, end))
    return found


def _sinos(text: str) -> list[ParsedNumber]:
    found: list[ParsedNumber] = []
    position = 0
    while (match := START.search(text, position)) is not None:
        start = match.start()
        readable, overrun = prefixes(text, start, hangul_only=not text[start].isdigit())
        if overrun is not None:
            position = overrun
            continue
        reading = None if _numbered(text, start) else _reading(text, start, readable)
        if reading is None:
            position = match.end()
            continue
        found.append(reading)
        position = reading.end
    return found


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; a Hangul-only number needs a counter such as 원 after it."""
    text = running_text(MODULE, "text", text)
    text = ascii_digits(text)
    with localcontext(prec=PRECISION):
        sinos = _sinos(text)
    return tuple(sorted((*sinos, *_natives(text)), key=lambda item: item.start))


__all__ = ["extract", "parse"]
