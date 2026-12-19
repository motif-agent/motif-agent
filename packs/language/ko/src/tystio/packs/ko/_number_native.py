import re
from collections.abc import Iterator
from types import MappingProxyType

from tystio.packs._shared.text import one_of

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
    "시",
    "달",
    "군데",
    "그릇",
    "켤레",
    "벌",
    "채",
)
NATIVE_COUNTERS_UNSPACED = frozenset({"개", "명", "살", "마리"})
NATIVE_WORD = (
    rf"(?:{one_of(tuple(NATIVE_TENS))})(?:\s?(?:{one_of(tuple(NATIVE_ONES))}))?"
    rf"|{one_of((*NATIVE_ONES, *NATIVE_ALONE))}"
)
NATIVE_COUNTED = re.compile(
    rf"(?<![가-힣0-9])(?P<word>{NATIVE_WORD})(?P<space>\s?)(?P<counter>{one_of(NATIVE_COUNTERS)})"
)


def native(text: str) -> int | None:
    """The value of a whole native numeral such as 스물셋, ``None`` when the text is not one."""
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


def counted_natives(text: str) -> Iterator[re.Match[str]]:
    """Native numerals before a counter, spaced or joined where the counter allows it."""
    for match in NATIVE_COUNTED.finditer(text):
        if match.group("space") or match.group("counter") in NATIVE_COUNTERS_UNSPACED:
            yield match
