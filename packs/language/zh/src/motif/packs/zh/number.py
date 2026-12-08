import re
from decimal import Decimal, localcontext
from itertools import islice
from types import MappingProxyType

from motif.agent.contracts import ParsedNumber
from motif.agent.contracts.number import MAX_DIGITS, PRECISION, convert, normalize, search

MODULE = "packs/zh/number.py"
MAX_RUN = 32
WINDOW = 16
DIGITS = MappingProxyType(
    {
        **dict.fromkeys("零〇", 0),
        **dict.fromkeys("一壹", 1),
        **dict.fromkeys("二两贰貳兩", 2),
        **dict.fromkeys("三叁參", 3),
        **dict.fromkeys("四肆", 4),
        **dict.fromkeys("五伍", 5),
        **dict.fromkeys("六陆陸", 6),
        **dict.fromkeys("七柒", 7),
        **dict.fromkeys("八捌", 8),
        **dict.fromkeys("九玖", 9),
    }
)
POSITIONAL = MappingProxyType(
    {character: str(DIGITS[character]) for character in "〇零一二三四五六七八九"}
)
ZEROS = frozenset("零〇")
SMALL_UNITS = MappingProxyType(
    {
        **dict.fromkeys("十拾", 10),
        **dict.fromkeys("百佰", 100),
        **dict.fromkeys("千仟", 1000),
    }
)
BIG_UNITS = MappingProxyType({**dict.fromkeys("万萬", 10**4), **dict.fromkeys("亿億", 10**8)})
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
AGREEMENT_FIRST = "预預合条條契节節公制签簽违違履邀特和婚赴守失解租立誓爽"
CURRENCY_WORDS = ("人民币", "人民幣", "美元", "港币", "港幣", "欧元", "歐元", "日元")
APPROXIMATE_BEFORE = re.compile(
    rf"(?:大概|(?<!最)近|(?<![{AGREEMENT_FIRST}])[约約](?:有|为|為|合)?)"
    rf"(?:{'|'.join(CURRENCY_WORDS)})?$"
)
NEGATIVE = ("负", "負", "-", "−")
SIGN_BEFORE = re.compile(r"(?:(?<![0-9A-Za-z.,])[-−]|[负負])$")
HALF_WIDTH = MappingProxyType(str.maketrans("０１２３４５６７８９，．", "0123456789,."))
ARABIC = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
HANZI = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
BIG = "".join(BIG_UNITS)
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<hanzi>[{HANZI}])")
ABOUT_UNIT = re.compile(rf"(?<=[\d{HANZI}])[{ABOUT}](?=[{BIG}])")
INSIDE = rf"[{POINTS}](?=[{''.join(POSITIONAL)}])|[{ABOUT}](?=[{BIG}])"
PIECE = re.compile(rf"(?P<arabic>{ARABIC})|(?P<hanzi>[{HANZI}])|(?P<inside>{INSIDE})")
CANDIDATE = re.compile(rf"(?<![\d.,])(?:{ARABIC}|[{HANZI}])(?:{ARABIC}|[{HANZI}]|{INSIDE})*")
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
YEAR_DIGITS = 4


class _Unreadable(Exception):
    """A problem that ``parse`` reports as a ValueError and ``extract`` skips."""


def _digits(text: str) -> Decimal:
    if len(text) > MAX_DIGITS:
        raise _Unreadable(f"has more than {MAX_DIGITS} digits")
    return Decimal("".join(POSITIONAL[character] for character in text))


def _arabic(token: str) -> Decimal:
    value = convert(token)
    if value is None:
        raise _Unreadable(f"has more than {MAX_DIGITS} digits")
    return value


def _hanzi(text: str) -> Decimal:
    total = Decimal(0)
    section = Decimal(0)
    current: Decimal | None = None
    after_zero = False
    last_small = 10**4
    scales: list[int] = []
    last_unit: int | None = None
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            break
        position = match.end()
        kind, token = match.lastgroup, match.group()
        if token in ZEROS:
            if current is not None and current != 0:
                raise _Unreadable("has two numbers in a row")
            current, after_zero = Decimal(0), last_unit is not None
        elif kind == "arabic" or token in DIGITS:
            if current is not None and not (current == 0 and after_zero):
                raise _Unreadable("has two numbers in a row")
            current = _arabic(token) if kind == "arabic" else Decimal(DIGITS[token])
        elif token in SMALL_UNITS:
            unit = SMALL_UNITS[token]
            if unit == 10 and current == 0 and after_zero:
                current = None
            implied = current is None and (section == 0 or unit == 10)
            if unit >= last_small or current == 0 or (current is None and not implied):
                raise _Unreadable(f"misplaces {token}")
            section += (Decimal(1) if current is None else current) * unit
            current, after_zero, last_small, last_unit = None, False, unit, unit
        else:
            unit = BIG_UNITS[token]
            section += Decimal(0) if current is None else current
            if scales and unit == scales[-1]:
                raise _Unreadable(f"repeats {token}")
            if scales and unit > scales[-1]:
                if len(scales) > 1 or section:
                    raise _Unreadable(f"misplaces {token}")
                total *= unit
                scales[-1] *= unit
            else:
                total += (section or Decimal(1)) * unit
                scales.append(unit)
            section, current, after_zero, last_small = Decimal(0), None, False, 10**4
            last_unit = unit
    if position != len(text) or not text:
        raise _Unreadable("is not a Chinese number")
    if current is not None and not after_zero and last_unit is not None and last_unit > 10:
        if current == current.to_integral_value() and 0 < current < 10:
            current *= last_unit // 10
    return total + section + (Decimal(0) if current is None else current)


def _decimal(text: str, point: str) -> Decimal:
    whole, _, rest = text.partition(point)
    fraction = rest.rstrip(BIG)
    units = rest[len(fraction) :]
    if not whole or not fraction or any(character not in POSITIONAL for character in fraction):
        raise _Unreadable("is not a Chinese number")
    value = _hanzi(whole) + _digits(fraction).scaleb(-len(fraction))
    if not units:
        return value
    if units not in UNIT_SUFFIXES or any(character in BIG_UNITS for character in whole):
        raise _Unreadable(f"misplaces {units[-1]}")
    return value * UNIT_SUFFIXES[units]


def _value(text: str, *, year: bool = False) -> tuple[Decimal, bool]:
    body, about = ABOUT_UNIT.subn("", text, count=1)
    positional = len(body) > 1 and all(character in POSITIONAL for character in body)
    if positional and (year or "〇" in body):
        return _digits(body), bool(about)
    point = next((point for point in POINTS if point in body), None)
    if point is not None:
        return _decimal(body, point), bool(about)
    return _hanzi(body), bool(about)


def _strip(body: str, words: tuple[str, ...]) -> tuple[str, bool]:
    for word in words:
        if body.startswith(word) and body != word:
            return body[len(word) :].lstrip(), True
    return body, False


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; 约 or 近 before, 多 or 左右 after make it inexact."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    body = text.translate(HALF_WIDTH).strip()
    body, before = _strip(body, APPROXIMATE)
    after = body.endswith(APPROXIMATE_AFTER) and body.rstrip("".join(APPROXIMATE_AFTER)) != ""
    for word in APPROXIMATE_AFTER if after else ():
        body = body.removesuffix(word)
    body, negative = _strip(body, NEGATIVE)
    with localcontext(prec=PRECISION):
        try:
            value, about = _value(body.strip())
        except _Unreadable as problem:
            raise ValueError(f"{MODULE}: text: {text!r} {problem}") from None
        start = len(text) - len(text.lstrip())
        end = len(text.rstrip())
        sign = Decimal(-1) if negative else Decimal(1)
        exact = not (before or after or about)
        return ParsedNumber(normalize(sign * value), exact, text[start:end], start, end)


def _counted(plain: str, end: int) -> bool:
    return plain.startswith(COUNTERS, end + 1 if plain[end : end + 1] in ABOUT else end)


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
        try:
            value, about = _value(plain[start:end], year=year)
        except _Unreadable:
            continue
        sign = search(SIGN_BEFORE, plain, start, window=WINDOW)
        if sign is not None:
            start, value = sign.start(), -value
        approximate = search(APPROXIMATE_BEFORE, plain, start, window=WINDOW)
        exact = not (approximate or about or plain.startswith(APPROXIMATE_AFTER, end))
        return ParsedNumber(normalize(value), exact, text[start:end], start, end)
    return None


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; Hanzi alone needs a measure word such as 个; 第 marks none."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    plain = text.translate(HALF_WIDTH)
    found: list[ParsedNumber] = []
    with localcontext(prec=PRECISION):
        for match in CANDIDATE.finditer(plain):
            if _numbered(plain, match.start()):
                continue
            reading = _reading(text, plain, match)
            if reading is not None:
                found.append(reading)
    return tuple(found)


__all__ = ["extract", "parse"]
