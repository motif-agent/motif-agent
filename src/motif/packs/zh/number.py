import re
from decimal import Decimal

from motif.agent.contracts import ParsedNumber

MODULE = "packs/zh/number.py"
DIGITS = {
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
ZEROS = frozenset("零〇")
SMALL_UNITS = {
    **dict.fromkeys("十拾", 10),
    **dict.fromkeys("百佰", 100),
    **dict.fromkeys("千仟", 1000),
}
BIG_UNITS = {**dict.fromkeys("万萬", 10**4), **dict.fromkeys("亿億", 10**8)}
APPROXIMATE = ("大约", "大概", "将近", "約", "约")
APPROXIMATE_AFTER = ("多", "余", "餘", "左右", "上下")
AGREEMENTS = tuple(
    first + last
    for first in "预預合条條契节節公制签簽违違履邀特和婚赴守失解租立誓爽"
    for last in "约約"
)
NEGATIVE = ("负", "負", "-", "−")
HALF_WIDTH = str.maketrans("０１２３４５６７８９，．", "0123456789,.")
ARABIC = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
HANZI = "".join((*DIGITS, *SMALL_UNITS, *BIG_UNITS))
TOKEN = re.compile(rf"(?P<arabic>{ARABIC})|(?P<hanzi>[{HANZI}])")
CANDIDATE = re.compile(rf"(?<![\d.,])(?:{ARABIC}|[{HANZI}])(?:{ARABIC}|[{HANZI}])*")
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


def _integral(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value.normalize()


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
                raise ValueError(f"{MODULE}: text: {text!r} has two numbers in a row")
            current, after_zero = Decimal(0), last_unit is not None
        elif kind == "arabic" or token in DIGITS:
            if current is not None and not (current == 0 and after_zero):
                raise ValueError(f"{MODULE}: text: {text!r} has two numbers in a row")
            current = (
                Decimal(token.replace(",", "")) if kind == "arabic" else Decimal(DIGITS[token])
            )
        elif token in SMALL_UNITS:
            unit = SMALL_UNITS[token]
            if unit == 10 and current == 0 and after_zero:
                current = None
            implied = current is None and (section == 0 or unit == 10)
            if unit >= last_small or current == 0 or (current is None and not implied):
                raise ValueError(f"{MODULE}: text: {text!r} misplaces {token}")
            section += (Decimal(1) if current is None else current) * unit
            current, after_zero, last_small, last_unit = None, False, unit, unit
        else:
            unit = BIG_UNITS[token]
            section += Decimal(0) if current is None else current
            if scales and unit == scales[-1]:
                raise ValueError(f"{MODULE}: text: {text!r} repeats {token}")
            if scales and unit > scales[-1]:
                if len(scales) > 1 or section:
                    raise ValueError(f"{MODULE}: text: {text!r} misplaces {token}")
                total *= unit
                scales[-1] *= unit
            else:
                total += (section or Decimal(1)) * unit
                scales.append(unit)
            section, current, after_zero, last_small = Decimal(0), None, False, 10**4
            last_unit = unit
    if position != len(text) or not text:
        raise ValueError(f"{MODULE}: text: {text!r} is not a Chinese number")
    if current is not None and not after_zero and last_unit is not None and last_unit > 10:
        if current == current.to_integral_value() and 0 < current < 10:
            current *= last_unit // 10
    return total + section + (Decimal(0) if current is None else current)


def _strip(body: str, words: tuple[str, ...]) -> tuple[str, bool]:
    for word in words:
        if body.startswith(word) and body != word:
            return body[len(word) :].lstrip(), True
    return body, False


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; 约 before or 多, 余, 左右 after make it inexact."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    body = text.translate(HALF_WIDTH).strip()
    body, before = _strip(body, APPROXIMATE)
    after = body.endswith(APPROXIMATE_AFTER) and body.rstrip("".join(APPROXIMATE_AFTER)) != ""
    for word in APPROXIMATE_AFTER if after else ():
        body = body.removesuffix(word)
    body, negative = _strip(body, NEGATIVE)
    value = _hanzi(body.strip())
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    sign = Decimal(-1) if negative else Decimal(1)
    return ParsedNumber(_integral(sign * value), not (before or after), text[start:end], start, end)


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; a Hanzi-only number needs a measure word such as 个 or 元."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    plain = text.translate(HALF_WIDTH)
    found: list[ParsedNumber] = []
    for match in CANDIDATE.finditer(plain):
        pieces = list(TOKEN.finditer(plain, match.start(), match.end()))
        for count in range(len(pieces), 0, -1):
            last = pieces[count - 1]
            start, end = match.start(), last.end()
            span = plain[start:end]
            has_digits = any(character.isdigit() for character in span)
            if not has_digits and not plain.startswith(COUNTERS, end):
                continue
            if has_digits and last.group() in DIGITS:
                continue
            try:
                value = _hanzi(span)
            except ValueError:
                continue
            before = plain[:start]
            approximate = before.endswith(APPROXIMATE) and not before.endswith(AGREEMENTS)
            exact = not approximate and not plain.startswith(APPROXIMATE_AFTER, end)
            found.append(ParsedNumber(_integral(value), exact, text[start:end], start, end))
            break
    return tuple(found)


__all__ = ["extract", "parse"]
