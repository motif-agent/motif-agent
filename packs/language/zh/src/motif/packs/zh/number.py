"""Chinese numbers for ``number.parse`` and ``number.extract``: digits and Hanzi numerals."""

import re
from decimal import Decimal, localcontext
from itertools import islice
from types import MappingProxyType

from motif.agent.contracts import ParsedNumber
from motif.agent.contracts.number import MAX_DIGITS, PRECISION, normalize, search
from motif.packs._shared.limits import running_text, value_text
from motif.packs._shared.text import one_of
from motif.packs.zh._hanzi import (
    ARABIC,
    BIG_UNITS,
    DIGITS,
    HANZI,
    SMALL_UNITS,
    Misfit,
    Unreadable,
)
from motif.packs.zh._hanzi import read as read_hanzi

MODULE = "packs/zh/number.py"
MAX_RUN = 32
WINDOW = 16
POSITIONAL = MappingProxyType(
    {character: str(DIGITS[character]) for character in "〇零一二三四五六七八九"}
)
UNIT_SUFFIXES = MappingProxyType(
    {"万": 10**4, "萬": 10**4, "亿": 10**8, "億": 10**8, "万亿": 10**12, "萬億": 10**12}
)
POINTS = "点點"
ABOUT = "多余餘"
APPROXIMATE = (
    "大约",
    "大概",
    "将近",
    "將近",
    "约有",
    "约为",
    "约合",
    "約有",
    "約為",
    "約合",
    "約",
    "约",
    "近",
)
APPROXIMATE_AFTER = ("多", "余", "餘", "左右", "上下")
AGREEMENT_FIRST = "预預合条條契节節公制签簽违違履邀特和婚赴守失解租立誓爽缔締相隐隱纽紐"
CURRENCY_WORDS = ("人民币", "人民幣", "美元", "港币", "港幣", "欧元", "歐元", "日元")
APPROXIMATE_BEFORE = re.compile(
    rf"(?:大概|(?<!最)近|(?<![{AGREEMENT_FIRST}])[约約](?:有|为|為|合)?)"
    rf"(?:{'|'.join(CURRENCY_WORDS)})?$"
)
BELOW_ZERO = "零下"
NEGATIVE = ("负", "負", BELOW_ZERO, "-", "−")
SIGN_BEFORE = re.compile(rf"(?:(?<![0-9A-Za-z.,])[-−]|[负負]|{BELOW_ZERO})$")
HALF_WIDTH = MappingProxyType(str.maketrans("０１２３４５６７８９，．", "0123456789,."))
BIG = "".join(BIG_UNITS)
ABOUT_UNIT = re.compile(rf"(?<=[0-9{HANZI}])[{ABOUT}](?=[{BIG}])")
INSIDE = rf"[{POINTS}](?=[{''.join(POSITIONAL)}])|[{ABOUT}](?=[{BIG}])"
PIECE = re.compile(rf"(?P<arabic>{ARABIC})|(?P<hanzi>[{HANZI}])|(?P<inside>{INSIDE})")
CANDIDATE = re.compile(rf"(?<![0-9.,])(?:{ARABIC}|[{HANZI}])(?:{ARABIC}|[{HANZI}]|{INSIDE})*")
COUNTERS = (
    "个",
    "個",
    "人",
    "元",
    "块",
    "塊",
    "美元",
    "欧元",
    "名",
    "位",
    "家",
    "件",
    "台",
    "张",
    "張",
    "本",
    "户",
    "戶",
    "辆",
    "輛",
    "套",
    "只",
    "条",
    "條",
    "次",
    "岁",
    "歲",
    "年",
    "天",
)
YEAR = "年"
ORDINAL = "第"
ALWAYS_VAGUE = "几幾"
VAGUE_COUNT = f"{ALWAYS_VAGUE}数數"
UPWARDS = "上"
NOT_HANZI = r"[^\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"
UNITS = "".join((*SMALL_UNITS, *BIG_UNITS))
VAGUE = re.compile(
    rf"[{ALWAYS_VAGUE}][{UNITS}]"
    rf"|(?:^|(?<={NOT_HANZI})|(?<=[约約{HANZI}]))[{VAGUE_COUNT}][{UNITS}]"
    rf"|(?:^|(?<={NOT_HANZI})|(?<=[有达達近成{HANZI}])){UPWARDS}[百佰千仟{BIG}]"
)
VAGUE_TAIL = re.compile(rf"[{VAGUE_COUNT}][{UNITS}]")
HEDGE_AFTER_COUNTER = re.compile(rf"\s?(?:{one_of(COUNTERS)})(?:{one_of(APPROXIMATE_AFTER)})(?!少)")
YEAR_DIGITS = 4


def _digits(text: str) -> Decimal:
    if len(text) > MAX_DIGITS:
        raise Unreadable(f"has more than {MAX_DIGITS} digits")
    return Decimal("".join(POSITIONAL[character] for character in text))


def _decimal(text: str, point: str) -> Decimal:
    whole, _, rest = text.partition(point)
    fraction = rest.rstrip(BIG)
    units = rest[len(fraction) :]
    if not whole or not fraction or any(character not in POSITIONAL for character in fraction):
        raise Unreadable("is not a Chinese number")
    value = read_hanzi(whole) + _digits(fraction).scaleb(-len(fraction))
    if not units:
        return value
    if units not in UNIT_SUFFIXES or any(character in BIG_UNITS for character in whole):
        raise Unreadable(f"misplaces {units[-1]}")
    return value * UNIT_SUFFIXES[units]


def _value(text: str, *, year: bool = False) -> tuple[Decimal, bool]:
    body, about = ABOUT_UNIT.subn("", text, count=1)
    positional = len(body) > 1 and all(character in POSITIONAL for character in body)
    if positional and (year or "〇" in body):
        return _digits(body), bool(about)
    point = next((point for point in POINTS if point in body), None)
    if point is not None:
        return _decimal(body, point), bool(about)
    return read_hanzi(body), bool(about)


def _strip(body: str, words: tuple[str, ...]) -> tuple[str, bool]:
    for word in words:
        if body.startswith(word) and body != word:
            return body[len(word) :].lstrip(), True
    return body, False


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; 约 or 近 before, 多 or 左右 after make it inexact."""
    text = value_text(MODULE, "text", text)
    body = text.translate(HALF_WIDTH).strip()
    body, before = _strip(body, APPROXIMATE)
    after = body.endswith(APPROXIMATE_AFTER) and body.rstrip("".join(APPROXIMATE_AFTER)) != ""
    for word in APPROXIMATE_AFTER if after else ():
        body = body.removesuffix(word)
    body, negative = _strip(body, NEGATIVE)
    with localcontext(prec=PRECISION):
        try:
            value, about = _value(body.strip())
        except Unreadable as problem:
            raise ValueError(f"{MODULE}: text: {text!r} {problem}") from None
        start = len(text) - len(text.lstrip())
        end = len(text.rstrip())
        sign = Decimal(-1) if negative else Decimal(1)
        exact = not (before or after or about)
        return ParsedNumber(normalize(sign * value), exact, text[start:end], start, end)


def _counted(plain: str, end: int) -> bool:
    return plain.startswith(COUNTERS, end + 1 if plain[end : end + 1] in ABOUT else end)


def _hedged_after(plain: str, end: int) -> bool:
    """Whether 左右 or 多 follows the number, directly or after its measure word."""
    return plain.startswith(APPROXIMATE_AFTER, end) or bool(HEDGE_AFTER_COUNTER.match(plain, end))


def _vague(plain: str, start: int) -> bool:
    """几百 or 有上百 hedge the count; 数 or 上 ending a word (总数百个, 加上百元) does not."""
    return start > 0 and VAGUE.match(plain, start - 1) is not None


def _numbered(plain: str, start: int) -> bool:
    before = plain[max(0, start - 2) : start]
    return before.removesuffix(" ").endswith(ORDINAL)


def _reading(text: str, plain: str, match: re.Match[str]) -> ParsedNumber | None:
    pieces = list(islice(PIECE.finditer(plain, match.start(), match.end()), MAX_RUN))
    arabic = [piece.lastgroup == "arabic" for piece in pieces]
    start = match.start()
    for count in range(len(pieces), 0, -1):
        last = pieces[count - 1]
        end = last.end()
        has_digits = any(arabic[:count])
        year = not has_digits and count == YEAR_DIGITS and plain.startswith(YEAR, end)
        if not has_digits and not _counted(plain, end):
            continue
        if has_digits and last.group() in DIGITS:
            continue
        if VAGUE_TAIL.match(plain, end):
            return None
        try:
            value, about = _value(plain[start:end], year=year)
        except Misfit:
            return None
        except Unreadable:
            continue
        sign = search(SIGN_BEFORE, plain, start, window=WINDOW)
        if sign is not None:
            start, value = sign.start(), -value
        approximate = search(APPROXIMATE_BEFORE, plain, start, window=WINDOW)
        exact = not (approximate or about or _hedged_after(plain, end))
        return ParsedNumber(normalize(value), exact, text[start:end], start, end)
    return None


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; Hanzi alone needs a measure word (个); 第, 几百 mark none."""
    text = running_text(MODULE, "text", text)
    plain = text.translate(HALF_WIDTH)
    found: list[ParsedNumber] = []
    with localcontext(prec=PRECISION):
        for match in CANDIDATE.finditer(plain):
            if _numbered(plain, match.start()) or _vague(plain, match.start()):
                continue
            reading = _reading(text, plain, match)
            if reading is not None:
                found.append(reading)
    return tuple(found)


__all__ = ["extract", "parse"]
