"""Korean numbers: ``삼억 오천만``, ``3억 5천만``, ``1,500만``, ``스물다섯``."""

import re
from decimal import Decimal

from motif.agent.contracts import ParsedNumber

MODULE = "packs/ko/number.py"
DIGITS = {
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
SMALL_UNITS = {"십": 10, "백": 100, "천": 1000}
BIG_UNITS = {"만": 10**4, "억": 10**8, "조": 10**12, "경": 10**16}
NATIVE_TENS = {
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
NATIVE_ONES = {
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
NATIVE_ALONE = {"스무": 20}
APPROXIMATE = ("약", "대략", "대충", "얼추")
APPROXIMATE_AFTER = ("여", "가량", "정도", "쯤", "남짓", "안팎")
NEGATIVE = ("마이너스", "-", "−")
ARABIC = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
SINO = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<sino>[{SINO}])|(?P<space>\s+)")
HANGUL = re.compile("[가-힣]")
# A run that may hold a number: 35만, 3억 5천만, 1,500만, 삼억 오천만.
CANDIDATE = re.compile(
    rf"(?<![\d.,])(?:{ARABIC})(?:\s?(?:[{SINO}]+|{ARABIC}))*"
    rf"|(?<![가-힣\d])[{SINO}]{{2,}}(?:\s[{SINO}]+)*"
)
# Words that follow a number written only in Hangul, so that 구조 or 이천에 is not read as one.
COUNTERS = ("원", "달러", "명", "개", "건", "대", "장", "권", "회", "번", "주", "세대", "가구")
# Particles and endings that may follow a number: 3억이, 5천만에, 3억여 원, 1,500만 이상.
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
    "와",
    "과",
    "씩",
    "부터",
    "까지",
    "만큼",
    "짜리",
    *APPROXIMATE_AFTER,
)


def _decimal(text: str) -> Decimal:
    # ARABIC only matches digits, separating commas and one decimal point.
    return Decimal(text.replace(",", ""))


def _integral(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value.normalize()


def _native(text: str) -> int | None:
    if text in NATIVE_ALONE:
        return NATIVE_ALONE[text]
    for tens, base in (*NATIVE_TENS.items(), ("", 0)):
        if text.startswith(tens):
            rest = text[len(tens) :]
            if not rest and base:
                return base
            if rest in NATIVE_ONES:
                return base + NATIVE_ONES[rest]
    return None


def _sino(text: str) -> Decimal:
    """Read digits and units: 삼억 오천만, 3억 5천만, 천이백, 1.5억."""
    total = Decimal(0)
    section = Decimal(0)
    current: Decimal | None = None
    last_small = 10**4
    last_big = 10**20
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            break
        position = match.end()
        kind, token = match.lastgroup, match.group()
        if kind == "space":
            continue
        if kind == "arabic" or token in DIGITS:
            if current is not None:
                raise ValueError(f"{MODULE}: text: {text!r} has two numbers in a row")
            current = _decimal(token) if kind == "arabic" else Decimal(DIGITS[token])
        elif token in SMALL_UNITS:
            unit = SMALL_UNITS[token]
            if unit >= last_small:
                raise ValueError(f"{MODULE}: text: {text!r} repeats or reverses {token}")
            section += (Decimal(1) if current is None else current) * unit
            current, last_small = None, unit
        else:
            unit = BIG_UNITS[token]
            if unit >= last_big:
                raise ValueError(f"{MODULE}: text: {text!r} repeats or reverses {token}")
            section += Decimal(0) if current is None else current
            total += (section or Decimal(1)) * unit
            section, current, last_small, last_big = Decimal(0), None, 10**4, unit
    if position != len(text):
        raise ValueError(f"{MODULE}: text: {text!r} is not a Korean number")
    return total + section + (Decimal(0) if current is None else current)


def _read(text: str) -> tuple[Decimal, bool]:
    body = text.strip()
    exact = True
    for word in APPROXIMATE:
        if body.startswith(word) and body != word:
            body, exact = body[len(word) :].lstrip(), False
            break
    sign = Decimal(1)
    for word in NEGATIVE:
        if body.startswith(word) and body != word:
            body, sign = body[len(word) :].lstrip(), Decimal(-1)
            break
    if not body:
        raise ValueError(f"{MODULE}: text: {text!r} has no number")
    native = _native(body)
    value = Decimal(native) if native is not None else _sino(body)
    return _integral(sign * value), exact


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number. ``약`` in front makes it inexact."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    value, exact = _read(text)
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return ParsedNumber(value, exact, text[start:end], start, end)


def _word_ends(text: str, end: int) -> bool:
    following = text[end : end + 1]
    return not HANGUL.fullmatch(following) or text.startswith(PARTICLES, end)


def _counted(text: str, end: int) -> bool:
    """A counter follows at ``end``, at most one space away, and ends its word: 원, 명이."""
    rest = text[end:].lstrip()
    position = len(text) - len(rest)
    if position - end > 1:
        return False
    return any(
        rest.startswith(counter) and _word_ends(text, position + len(counter))
        for counter in COUNTERS
    )


def _reading(text: str, start: int, pieces: list[re.Match[str]]) -> ParsedNumber | None:
    """The longest leading run of pieces that reads as one number and ends a word."""
    for count in range(len(pieces), 0, -1):
        last = pieces[count - 1]
        end = last.end()
        span = text[start:end]
        hangul_only = not any(character.isdigit() for character in span)
        if hangul_only and not _counted(text, end):
            continue
        # 3억이, 1,500만 이상: after Arabic digits a trailing Hangul digit is a particle.
        if not hangul_only and last.group() in DIGITS:
            continue
        if last.lastgroup != "arabic" and not (_word_ends(text, end) or _counted(text, end)):
            continue
        try:
            value = _sino(span)
        except ValueError:
            continue
        exact = not text[:start].rstrip().endswith(APPROXIMATE) and not text.startswith(
            APPROXIMATE_AFTER, end
        )
        return ParsedNumber(_integral(value), exact, span, start, end)
    return None


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text.

    A number with Arabic digits is always found. A number written only in Hangul is found
    when a counter such as 원 or 명 follows it, since words like 구조 or 이천 read as numbers.
    """
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    found: list[ParsedNumber] = []
    for match in CANDIDATE.finditer(text):
        pieces = [
            piece
            for piece in TOKEN.finditer(text, match.start(), match.end())
            if piece.lastgroup != "space"
        ]
        reading = _reading(text, match.start(), pieces)
        if reading is not None:
            found.append(reading)
    return tuple(found)


__all__ = ["extract", "parse"]
