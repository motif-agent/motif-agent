from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from tystio.agent.contracts.number import MAX_DIGITS, convert

ONES = MappingProxyType(
    {
        word: value
        for value, word in enumerate(
            "zero one two three four five six seven eight nine ten eleven twelve thirteen "
            "fourteen fifteen sixteen seventeen eighteen nineteen".split()
        )
    }
)
TENS = MappingProxyType(
    {
        word: value * 10
        for value, word in enumerate(
            "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
        )
    }
)
HUNDRED = "hundred"
DOZEN = "dozen"
A_DOZEN = 12
HALF = "half"
A_HALF = ("a", HALF)
HALF_HUNDRED = 50
MAX_SCALE = 10**15
SCALES = MappingProxyType(
    {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
)
ARTICLES = frozenset({"a", "an"})


class _Last(StrEnum):
    NONE = ""
    ONES = "ones"
    TENS = "tens"
    ARABIC = "arabic"
    HUNDRED = "hundred"
    SCALE = "scale"
    AND = "and"
    AND_A = "and a"
    HALF = "half"
    FRACTION = "fraction"
    ARTICLE = "article"
    DOZEN = "dozen"


BEFORE_A_HALF = frozenset({_Last.ONES, _Last.TENS, _Last.ARABIC, _Last.HUNDRED, _Last.SCALE})
BEFORE_ONES = frozenset({_Last.ONES, _Last.ARABIC, _Last.ARTICLE, _Last.HALF, _Last.FRACTION})
BEFORE_TENS = BEFORE_ONES | {_Last.TENS}
BEFORE_HUNDRED = frozenset({_Last.ONES, _Last.ARTICLE, _Last.ARABIC, _Last.NONE})


@dataclass
class _Walk:
    words: Sequence[str]
    total: Decimal = Decimal(0)
    small: Decimal = Decimal(0)
    last: _Last = _Last.NONE
    last_scale: int = MAX_SCALE
    before: _Last = _Last.NONE

    def following(self, index: int) -> str:
        return self.words[index + 1] if index + 1 < len(self.words) else ""


@dataclass(frozen=True)
class Walked:
    length: int
    value: Decimal
    problem: str


type Step = Callable[[_Walk, int, str], str | bool]


def _and(state: _Walk, index: int, word: str) -> str | bool:
    following = state.following(index)
    halved = tuple(state.words[index + 1 : index + 1 + len(A_HALF)]) == A_HALF
    if halved and state.last in BEFORE_A_HALF:
        state.before, state.last = state.last, _Last.AND
    elif state.last not in (_Last.HUNDRED, _Last.SCALE) or not (
        following in ONES or following in TENS
    ):
        return "has a misplaced 'and'"
    return False


def _half(state: _Walk, index: int, word: str) -> str | bool:
    if state.last != _Last.AND_A:
        return "has a misplaced 'half'"
    if state.before == _Last.SCALE:
        state.total, state.last = state.total + Decimal(state.last_scale) / 2, _Last.HALF
    elif state.before == _Last.HUNDRED:
        state.small, state.last = state.small + HALF_HUNDRED, _Last.HALF
    else:
        state.small, state.last = state.small + Decimal("0.5"), _Last.FRACTION
    return True


def _article(state: _Walk, index: int, word: str) -> str | bool:
    if state.last == _Last.AND:
        state.last = _Last.AND_A
        return False
    following = state.following(index)
    if state.last != _Last.NONE or not (following in (HUNDRED, DOZEN) or following in SCALES):
        return f"has a misplaced {word!r}"
    state.small, state.last = Decimal(1), _Last.ARTICLE
    return False


def _ones(state: _Walk, index: int, word: str) -> str | bool:
    if state.last in BEFORE_ONES or (state.last == _Last.TENS and ONES[word] >= 10):
        return "has two numbers in a row"
    state.small, state.last = state.small + ONES[word], _Last.ONES
    return True


def _tens(state: _Walk, index: int, word: str) -> str | bool:
    if state.last in BEFORE_TENS:
        return "has two numbers in a row"
    state.small, state.last = state.small + TENS[word], _Last.TENS
    return True


def _hundred(state: _Walk, index: int, word: str) -> str | bool:
    if state.last not in BEFORE_HUNDRED or state.small >= 100:
        return "misplaces 'hundred'"
    counted = state.small if state.last != _Last.NONE else Decimal(1)
    state.small, state.last = counted * 100, _Last.HUNDRED
    return True


def _dozen(state: _Walk, index: int, word: str) -> str | bool:
    if state.last not in (_Last.ONES, _Last.ARTICLE):
        return "misplaces 'dozen'"
    state.small, state.last = state.small * A_DOZEN, _Last.DOZEN
    return True


def _scale(state: _Walk, index: int, word: str) -> str | bool:
    scale = SCALES[word]
    if scale >= state.last_scale or state.last in (_Last.SCALE, _Last.HALF):
        return f"misplaces {word!r}"
    state.total += (state.small if state.last != _Last.NONE else Decimal(1)) * scale
    state.small, state.last, state.last_scale = Decimal(0), _Last.SCALE, scale
    return True


def _arabic(state: _Walk, index: int, word: str) -> str | bool:
    rest = state.words[index + 1 :]
    scaled_later = state.last == _Last.SCALE and any(w == HUNDRED or w in SCALES for w in rest)
    if state.last != _Last.NONE and not scaled_later:
        return "has two numbers in a row"
    reading = convert(word)
    if reading is None:
        return f"has more than {MAX_DIGITS} digits"
    complete = state.last != _Last.SCALE
    state.small, state.last = reading, _Last.ARABIC
    return complete


STEPS: MappingProxyType[str, Step] = MappingProxyType(
    {
        "and": _and,
        HALF: _half,
        **dict.fromkeys(ARTICLES, _article),
        **dict.fromkeys(ONES, _ones),
        **dict.fromkeys(TENS, _tens),
        HUNDRED: _hundred,
        DOZEN: _dozen,
        **dict.fromkeys(SCALES, _scale),
    }
)


def walk(words: Sequence[str]) -> Walked:
    """The longest prefix that reads as one number, its value, and why reading stopped there."""
    state = _Walk(words)
    longest, value = 0, Decimal(0)
    for index, word in enumerate(words):
        if state.last == _Last.DOZEN:
            return Walked(longest, value, "has a word after 'dozen'")
        step = STEPS.get(word, _arabic)(state, index, word)
        if isinstance(step, str):
            return Walked(longest, value, step)
        if step:
            longest, value = index + 1, state.total + state.small
    return Walked(longest, value, "")
