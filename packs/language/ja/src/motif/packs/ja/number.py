"""Japanese numbers for ``number.parse`` and ``number.extract``: digits, kanji and 大字."""

import re
from decimal import Decimal, localcontext
from itertools import islice
from types import MappingProxyType

from motif.agent.contracts import ParsedNumber
from motif.agent.contracts.number import MAX_DIGITS, PRECISION, normalize, search
from motif.packs._shared.digits import ascii_digits
from motif.packs._shared.limits import running_text, value_text
from motif.packs._shared.text import one_of
from motif.packs.ja._kanji import (
    ARABIC,
    BIG_UNITS,
    DIGITS,
    KANJI,
    SMALL_UNITS,
    Misfit,
    Unreadable,
)
from motif.packs.ja._kanji import read as read_kanji

MODULE = "packs/ja/number.py"
MAX_RUN = 32
WINDOW = 16
POSITIONAL = MappingProxyType(
    {character: str(DIGITS[character]) for character in "〇零一二三四五六七八九"}
)
PUNCTUATION = MappingProxyType(str.maketrans("，．－", ",.-"))
ABOUT = "余"
ROUGHLY = "約"
WORDS_BEFORE = ("おおよそ", "およそ", "凡そ", "大体", "だいたい", "概ね", "おおむね", "ほぼ")
APPROXIMATE = (*WORDS_BEFORE, ROUGHLY)
APPROXIMATE_AFTER = ("余り", "あまり", "前後", "程度", "ほど", "くらい", "ぐらい", "余", "強", "弱")
LEVEL_GRADES = ("強", "弱")
GRADED_LEVELS = ("震度",)
GRADE_WINDOW = len(GRADED_LEVELS[0]) + 1
AGREEMENT_FIRST = "予契節規要制集婚公条誓解確特違盟先成協密締旧新"
APPROXIMATE_BEFORE = re.compile(
    rf"(?:{one_of(WORDS_BEFORE)}|(?<![{AGREEMENT_FIRST}]){ROUGHLY})\s?$"
)
NEGATIVE = ("マイナス", "-", "−", "△", "▲")
SIGN_BEFORE = re.compile(r"(?:(?<![0-9A-Za-z.,])[-−]|マイナス|[△▲])$")
BIG = "".join(BIG_UNITS)
ABOUT_UNIT = re.compile(rf"(?<=[0-9{KANJI}]){ABOUT}(?=[{BIG}])")
INSIDE = rf"{ABOUT}(?=[{BIG}])"
PIECE = re.compile(rf"(?P<arabic>{ARABIC})|(?P<kanji>[{KANJI}])|(?P<inside>{INSIDE})")
CANDIDATE = re.compile(rf"(?<![0-9.,])(?:{ARABIC}|[{KANJI}])(?:{ARABIC}|[{KANJI}]|{INSIDE})*")
COUNTERS = (
    "人",
    "名",
    "円",
    "ドル",
    "ユーロ",
    "個",
    "つ",
    "本",
    "枚",
    "台",
    "件",
    "回",
    "冊",
    "匹",
    "頭",
    "羽",
    "歳",
    "才",
    "社",
    "店",
    "軒",
    "階",
    "年",
    "か月",
    "ヶ月",
    "カ月",
    "ケ月",
    "箇月",
    "週間",
    "日",
    "時間",
    "分",
    "秒",
    "倍",
    "点",
    "割",
    "株",
    "票",
    "世帯",
)
ORDINAL = "第"
VAGUE_COUNT = "数何幾"
VAGUE_PRECEDED_BY = f"約{KANJI}"
VAGUE = re.compile(
    rf"(?:^|(?<=[^\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])|(?<=[{VAGUE_PRECEDED_BY}]))"
    rf"[{VAGUE_COUNT}][{''.join((*SMALL_UNITS, *BIG_UNITS))}]"
)
VAGUE_TAIL = re.compile(rf"[{VAGUE_COUNT}][{''.join((*SMALL_UNITS, *BIG_UNITS))}]")
HEDGE_AFTER_COUNTER = re.compile(rf"\s?(?:{one_of(COUNTERS)})(?:{one_of(APPROXIMATE_AFTER)})")


def _digits(text: str) -> Decimal:
    if len(text) > MAX_DIGITS:
        raise Unreadable(f"has more than {MAX_DIGITS} digits")
    return Decimal("".join(POSITIONAL[character] for character in text))


def _value(text: str) -> tuple[Decimal, bool]:
    body, about = ABOUT_UNIT.subn("", text, count=1)
    if len(body) > 1 and all(character in POSITIONAL for character in body):
        return _digits(body), bool(about)
    return read_kanji(body), bool(about)


def _strip(body: str, words: tuple[str, ...]) -> tuple[str, bool]:
    for word in words:
        if body.startswith(word) and body != word:
            return body[len(word) :].lstrip(), True
    return body, False


def _without_ending(body: str) -> tuple[str, bool]:
    for word in APPROXIMATE_AFTER:
        if body.endswith(word) and body != word:
            return body[: -len(word)].rstrip(), True
    return body, False


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; 約 before or 余り after make it inexact."""
    text = value_text(MODULE, "text", text)
    body = ascii_digits(text).translate(PUNCTUATION).strip()
    body, before = _strip(body, APPROXIMATE)
    body, after = _without_ending(body)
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
    return plain.startswith(COUNTERS, end + 1 if plain[end : end + 1] == ABOUT else end)


def _hedged_after(plain: str, start: int, end: int) -> bool:
    """Whether 程度 or 余り follows the number, directly or after its counter."""
    graded = plain[max(0, start - GRADE_WINDOW) : start].rstrip().endswith(GRADED_LEVELS)
    if graded and plain.startswith(LEVEL_GRADES, end):
        return False
    return plain.startswith(APPROXIMATE_AFTER, end) or bool(HEDGE_AFTER_COUNTER.match(plain, end))


def _vague(plain: str, start: int) -> bool:
    """数百, 何千 or 百数十 hedge the count; 数 ending a word (人数百人, 変数十個) does not."""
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
        if not has_digits and not _counted(plain, end):
            continue
        if has_digits and last.group() in DIGITS:
            continue
        if VAGUE_TAIL.match(plain, end):
            return None
        try:
            value, about = _value(plain[start:end])
        except Misfit:
            return None
        except Unreadable:
            continue
        sign = search(SIGN_BEFORE, plain, start, window=WINDOW)
        if sign is not None:
            start, value = sign.start(), -value
        approximate = search(APPROXIMATE_BEFORE, plain, start, window=WINDOW)
        exact = not (approximate or about or _hedged_after(plain, start, end))
        return ParsedNumber(normalize(value), exact, text[start:end], start, end)
    return None


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; kanji alone needs a counter (人); 第 or 数百 mark none."""
    text = running_text(MODULE, "text", text)
    plain = ascii_digits(text).translate(PUNCTUATION)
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
