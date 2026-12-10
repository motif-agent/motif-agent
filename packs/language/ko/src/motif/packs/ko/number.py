"""Korean numbers for ``number.parse`` and ``number.extract``: digits, Sino-Korean, native."""

import re
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from types import MappingProxyType

from motif.agent.contracts import ParsedNumber
from motif.agent.contracts.number import MAX_DIGITS, PRECISION, WINDOW, convert, normalize, search
from motif.packs.ko._shared.digits import ascii_digits
from motif.packs.ko._shared.limits import running_text, value_text
from motif.packs.ko._shared.text import one_of

MODULE = "packs/ko/number.py"
MYRIAD = 10**4
ORDINAL_WINDOW = 3
DIGITS = MappingProxyType(
    {
        "영": 0,
        "공": 0,
        "일": 1,
        "이": 2,
        "삼": 3,
        "사": 4,
        "오": 5,
        "육": 6,
        "륙": 6,
        "칠": 7,
        "팔": 8,
        "구": 9,
    }
)
SMALL_UNITS = MappingProxyType({"십": 10, "백": 100, "천": 1000})
BIG_UNITS = MappingProxyType({"만": 10**4, "억": 10**8, "조": 10**12, "경": 10**16})
NATIVE_TENS = MappingProxyType(
    {
        "열": 10,
        "스물": 20,
        "서른": 30,
        "마흔": 40,
        "쉰": 50,
        "예순": 60,
        "일흔": 70,
        "여든": 80,
        "아흔": 90,
    }
)
NATIVE_ONES = MappingProxyType(
    {
        "하나": 1,
        "한": 1,
        "둘": 2,
        "두": 2,
        "셋": 3,
        "세": 3,
        "석": 3,
        "넷": 4,
        "네": 4,
        "넉": 4,
        "다섯": 5,
        "여섯": 6,
        "일곱": 7,
        "여덟": 8,
        "아홉": 9,
    }
)
NATIVE_ALONE = MappingProxyType({"스무": 20})
LONE_UNITS = frozenset("십백천만")
LOOSE_UNITS = frozenset("조경")
POINT = "점"
APPROXIMATE = ("약", "대략", "대충", "얼추")
APPROXIMATE_AFTER = ("여", "가량", "정도", "쯤", "남짓", "안팎")
SPACED_APPROXIMATE = ("정도", "남짓", "안팎")
COUNTED_APPROXIMATE = ("가량", "정도", "쯤", "남짓", "안팎")
NEGATIVE = ("마이너스", "-", "−")
SIGNS = ("-", "−")
SPOKEN_SIGN = re.compile(r"(?<![가-힣A-Za-z0-9])마이너스\s?$")
ARABIC = r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?"
SINO = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<sino>[{SINO}])|(?P<space>\s+)")
PIECE = re.compile(rf"(?P<arabic>{ARABIC})|(?P<sino>[{SINO}])")
HANGUL = re.compile("[가-힣]")
START = re.compile(rf"(?<![0-9.,])[0-9]|(?<![가-힣0-9])[{SINO}]")
COUNTERS = (
    "원",
    "달러",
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
)
ATTACHED_COUNTERS = frozenset({"원", "달러", "명", "개", "건", "가구"})
JOINED_AFTER = ("원", "달러", "정도", "남짓", "안팎")
NATIVE_COUNTERS = (
    "개",
    "명",
    "살",
    "마리",
    "번",
    "사람",
    "분",
    "권",
    "장",
    "대",
    "잔",
    "병",
    "가지",
    "시간",
    "달",
    "군데",
    "그릇",
    "켤레",
    "벌",
    "채",
)
NATIVE_ATTACHED_COUNTERS = frozenset({"개", "명", "살", "마리"})
PARTICLES = (
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "에",
    "의",
    "도",
    "로",
    "으로",
    "와",
    "과",
    "씩",
    "부터",
    "까지",
    "만큼",
    "만",
    "보다",
    "밖에",
    "마다",
    "인",
    "입니다",
    "짜리",
    "대",
    *APPROXIMATE_AFTER,
)


COUNTER = re.compile(one_of(COUNTERS))
NATIVE_WORD = (
    rf"(?:{one_of(tuple(NATIVE_TENS))})(?:\s?(?:{one_of(tuple(NATIVE_ONES))}))?"
    rf"|{one_of((*NATIVE_ONES, *NATIVE_ALONE))}"
)
NATIVE_FOUND = re.compile(
    rf"(?<![가-힣0-9])(?P<word>{NATIVE_WORD})(?P<space>\s?)(?P<counter>{one_of(NATIVE_COUNTERS)})"
)

NO_BIG_UNIT = 10**20


@dataclass(frozen=True)
class State:
    """Running reading; ``room`` bounds what may follow the last unit, ``None`` when unbounded."""

    total: Decimal = Decimal(0)
    section: Decimal = Decimal(0)
    current: Decimal | None = None
    last_small: int = MYRIAD
    last_big: int = NO_BIG_UNIT
    room: Decimal | None = None
    big_room: Decimal | None = None


class _Misfit(str):
    """A refusal for a number too large for the place left after a unit."""

    __slots__ = ()


START_STATE = State()
type Prefixes = list[tuple[re.Match[str], State]]


def _approximate_before(before: str) -> bool:
    return before.endswith(APPROXIMATE) and any(
        before.endswith(word) and not before[: -len(word)][-1:].isalnum() for word in APPROXIMATE
    )


def _native(text: str) -> int | None:
    if text in NATIVE_ALONE:
        return NATIVE_ALONE[text]
    for tens, base in (*NATIVE_TENS.items(), ("", 0)):
        if text.startswith(tens):
            rest = text[len(tens) :]
            if not rest and base:
                return base
            if base and rest[:1].isspace():
                rest = rest[1:]
            if rest in NATIVE_ONES:
                return base + NATIVE_ONES[rest]
    return None


def _room(unit: int, count: Decimal) -> Decimal:
    return unit * Decimal(1).scaleb(min(0, int(count.as_tuple().exponent)))


def _fits(value: Decimal, room: Decimal | None) -> str | None:
    if room is None or value < room:
        return None
    return _Misfit(f"has {value:f} where only a number below {room.normalize():f} fits")


def _advance(state: State, kind: str | None, token: str) -> State | str:
    if kind == "arabic" or token in DIGITS:
        if state.current is not None:
            return "has two numbers in a row"
        if kind != "arabic":
            value: Decimal | None = Decimal(DIGITS[token])
        else:
            value = convert(token)
        if value is None:
            return f"has a number longer than {MAX_DIGITS} digits"
        return _fits(value, state.room) or replace(state, current=value)
    if token in SMALL_UNITS:
        return _small_unit(state, token)
    return _big_unit(state, token)


def _small_unit(state: State, token: str) -> State | str:
    unit = SMALL_UNITS[token]
    if unit >= state.last_small:
        return f"repeats or reverses {token}"
    count = Decimal(1) if state.current is None else state.current
    return _fits(count * unit, state.room) or replace(
        state,
        section=state.section + count * unit,
        current=None,
        last_small=unit,
        room=_room(unit, count),
    )


def _big_unit(state: State, token: str) -> State | str:
    unit = BIG_UNITS[token]
    if unit >= state.last_big:
        return f"repeats or reverses {token}"
    implied = state.current is None and state.last_small == MYRIAD
    if implied and state.total:
        return f"needs a count before {token}"
    count = Decimal(1) if implied else state.section + (state.current or Decimal(0))
    return _fits(count * unit, state.big_room) or State(
        total=state.total + count * unit,
        last_big=unit,
        room=_room(unit, count),
        big_room=_room(unit, count),
    )


def _value(state: State) -> Decimal:
    return state.total + state.section + (state.current or Decimal(0))


def _sino(text: str) -> Decimal:
    state = START_STATE
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            break
        position = match.end()
        if match.lastgroup != "space":
            advanced = _advance(state, match.lastgroup, match.group())
            if isinstance(advanced, str):
                raise ValueError(f"{MODULE}: text: {text!r} {advanced}")
            state = advanced
    if position != len(text):
        raise ValueError(f"{MODULE}: text: {text!r} is not a Korean number")
    return _value(state)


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
            if word in SPACED_APPROXIMATE and not rest[-2:-1].isspace():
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
    native = _native(body)
    if native is not None:
        value = Decimal(native)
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
    return not HANGUL.fullmatch(following) or text.startswith(PARTICLES, end)


@dataclass(frozen=True)
class _Counter:
    word: str
    end: int
    spaced: bool
    approximate: bool


def _counter_at(text: str, end: int) -> _Counter | None:
    position = end
    approximate = text.startswith("여", position)
    position += approximate
    spaced = text[position : position + 1].isspace()
    position += spaced
    counter = COUNTER.match(text, position)
    if counter is None:
        return None
    return _Counter(counter.group(), counter.end(), spaced, approximate)


def _hangul_counted(text: str, end: int, *, single: bool, last: str) -> bool:
    found = _counter_at(text, end)
    if found is None:
        return False
    loose = single or last in LOOSE_UNITS or found.word not in ATTACHED_COUNTERS
    return (found.spaced or found.approximate or not loose) and _word_ends(text, found.end)


def _approximate_after(text: str, end: int) -> bool:
    if text.startswith(APPROXIMATE_AFTER, end):
        return True
    if text[end : end + 1].isspace() and text.startswith(SPACED_APPROXIMATE, end + 1):
        return True
    if not HANGUL.match(text, end) and not HANGUL.match(text, end + 1):
        return False
    found = _counter_at(text, end)
    if found is None:
        return False
    after = found.end
    return text.startswith(COUNTED_APPROXIMATE, after) or (
        text[after : after + 1].isspace() and text.startswith(SPACED_APPROXIMATE, after + 1)
    )


def _apart(text: str, start: int, last: re.Match[str]) -> bool:
    """Digits after a space start another number before a word that is not 원, 달러 or 정도."""
    if last.lastgroup != "arabic" or last.start() == start:
        return False
    end = last.end()
    word = end + text[end : end + 1].isspace()
    if not text[last.start() - 1].isspace() or text.startswith(JOINED_AFTER, word):
        return False
    if word == end and COUNTER.match(text, end) is None and text.startswith(PARTICLES, end):
        return False
    return HANGUL.match(text, word) is not None


def _digits_end(text: str, end: int, last: re.Match[str]) -> bool:
    if last.group() in DIGITS:
        return False
    following = text[end : end + 1]
    joined = text.startswith(PARTICLES, end) or COUNTER.match(text, end) is not None
    if (following.isdigit() or following in SMALL_UNITS or following in BIG_UNITS) and not joined:
        return False
    return last.lastgroup == "arabic" or joined or not HANGUL.fullmatch(following)


def _prefixes(text: str, start: int, *, hangul_only: bool) -> tuple[Prefixes, int | None]:
    """Readable prefixes, and the end of a piece too large for its place, which voids the run."""
    found: Prefixes = []
    state = START_STATE
    position = start
    while True:
        piece = PIECE.match(text, position)
        if piece is None and found and text[position : position + 1].isspace():
            piece = PIECE.match(text, position + 1)
        loose = hangul_only and piece is not None and piece.lastgroup == "arabic"
        if piece is None or (loose and piece.start() != position):
            break
        advanced = _advance(state, piece.lastgroup, piece.group())
        if isinstance(advanced, _Misfit):
            return found, piece.end()
        if isinstance(advanced, str) or loose:
            break
        state = advanced
        found.append((piece, state))
        position = piece.end()
    return found, None


def _sign_start(text: str, start: int) -> int:
    before = text[max(0, start - 2) : start]
    if before.endswith(SIGNS):
        guard = before[:-1]
        return start if guard.isalnum() or guard in (".", ",") else start - 1
    if "스" not in before:
        return start
    spoken = search(SPOKEN_SIGN, text, start)
    return start if spoken is None else spoken.start()


def _numbered(text: str, start: int) -> bool:
    before = text[max(0, start - ORDINAL_WINDOW) : start]
    if "제" not in before:
        return False
    if before[-1:].isspace():
        before = before[:-1]
    return before.endswith("제") and not HANGUL.fullmatch(before[-2:-1])


def _reading(text: str, start: int, prefixes: Prefixes) -> ParsedNumber | None:
    hangul_only = not text[start].isdigit()
    for count in range(len(prefixes), 0, -1):
        last, state = prefixes[count - 1]
        end = last.end()
        single = count == 1
        if hangul_only:
            if single and last.group() not in LONE_UNITS:
                continue
            if not _hangul_counted(text, end, single=single, last=last.group()):
                continue
        elif _apart(text, start, last) or not _digits_end(text, end, last):
            continue
        begin = _sign_start(text, start)
        value = _value(state) if begin == start else -_value(state)
        before = text[max(0, begin - WINDOW) : begin].rstrip()
        exact = not _approximate_before(before) and not _approximate_after(text, end)
        return ParsedNumber(normalize(value), exact, text[begin:end], begin, end)
    return None


def _natives(text: str) -> list[ParsedNumber]:
    found = []
    for match in NATIVE_FOUND.finditer(text):
        attached = not match.group("space")
        if attached and match.group("counter") not in NATIVE_ATTACHED_COUNTERS:
            continue
        if not _word_ends(text, match.end()):
            continue
        word = match.group("word")
        start, end = match.start(), match.start() + len(word)
        before = text[max(0, start - WINDOW) : start].rstrip()
        exact = not _approximate_before(before) and not _approximate_after(text, end)
        found.append(ParsedNumber(Decimal(_native(word) or 0), exact, word, start, end))
    return found


def _sinos(text: str) -> list[ParsedNumber]:
    found: list[ParsedNumber] = []
    position = 0
    while (match := START.search(text, position)) is not None:
        start = match.start()
        prefixes, overrun = _prefixes(text, start, hangul_only=not text[start].isdigit())
        if overrun is not None:
            position = overrun
            continue
        reading = None if _numbered(text, start) else _reading(text, start, prefixes)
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
