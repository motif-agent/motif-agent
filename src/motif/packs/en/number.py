"""English numbers: ``three hundred fifty million``, ``350 million``, ``twenty-five``."""

import re
from decimal import Decimal

from motif.agent.contracts import ParsedNumber

MODULE = "packs/en/number.py"
ONES = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen".split()
    )
}
TENS = {
    word: value * 10
    for value, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
    )
}
HUNDRED = "hundred"
SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
ARTICLES = frozenset({"a", "an"})
APPROXIMATE = ("about", "around", "approximately", "roughly", "nearly", "almost", "circa", "~")
APPROXIMATE_AFTER = re.compile(r"^\s*(?:or so|odd)\b", re.IGNORECASE)
NEGATIVE = ("minus", "negative", "-", "−")
# Determiners that make a bare "one" a pronoun: the one, no one, every one.
PRONOUN_BEFORE = re.compile(r"\b(?:the|this|that|no|any|every|each|which|some)\s+$", re.IGNORECASE)
ARABIC = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
WORDS = "|".join(sorted((*ONES, *TENS, HUNDRED, *SCALES, *ARTICLES, "and"), key=len, reverse=True))
# Digits after a word and a hyphen (COVID-19) are part of a name, not a number.
TOKEN = re.compile(
    rf"(?:(?<![\w.,])(?<!\w-)(?P<arabic>{ARABIC})|(?<![\w.,])(?P<word>(?:{WORDS})))(?!\w)",
    re.IGNORECASE,
)
JOINER = re.compile(r"[\s-]+")


def _integral(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value.normalize()


def _read(words: list[str], text: str) -> Decimal:
    """Read number words and digits: ``three hundred and five``, ``3.5 million``."""
    total = Decimal(0)
    small = Decimal(0)
    last = ""  # the kind of the previous word
    last_scale = 10**15
    for index, word in enumerate(words):
        following = words[index + 1] if index + 1 < len(words) else ""
        if word == "and":
            if last not in ("hundred", "scale") or not (following in ONES or following in TENS):
                raise ValueError(f"{MODULE}: text: {text!r} has a misplaced 'and'")
            continue
        if word in ARTICLES:
            if last or not (following == HUNDRED or following in SCALES):
                raise ValueError(f"{MODULE}: text: {text!r} has a misplaced {word!r}")
            small, last = Decimal(1), "article"
        elif word in ONES:
            if last in ("ones", "arabic", "article") or (last == "tens" and ONES[word] >= 10):
                raise ValueError(f"{MODULE}: text: {text!r} has two numbers in a row")
            small += ONES[word]
            last = "ones"
        elif word in TENS:
            if last in ("ones", "tens", "arabic", "article"):
                raise ValueError(f"{MODULE}: text: {text!r} has two numbers in a row")
            small += TENS[word]
            last = "tens"
        elif word == HUNDRED:
            if last not in ("ones", "article", "") or small >= 100:
                raise ValueError(f"{MODULE}: text: {text!r} misplaces 'hundred'")
            small = (small or Decimal(1)) * 100
            last = "hundred"
        elif word in SCALES:
            scale = SCALES[word]
            if scale >= last_scale or last in ("scale", ""):
                raise ValueError(f"{MODULE}: text: {text!r} misplaces {word!r}")
            total += small * scale
            small, last, last_scale = Decimal(0), "scale", scale
        else:
            # Digits open a number, or follow a scale word when a smaller one comes after them:
            # 3 million 500 thousand, but not 1.5 million 2026.
            follows_scale = last == "scale" and any(word in SCALES for word in words[index:])
            if last and not follows_scale:
                raise ValueError(f"{MODULE}: text: {text!r} has two numbers in a row")
            small, last = Decimal(word.replace(",", "")), "arabic"
    return total + small


def _words(text: str) -> list[str] | None:
    """The words of ``text`` when it holds nothing but number words and digits."""
    words: list[str] = []
    position = 0
    for match in TOKEN.finditer(text):
        if text[position : match.start()].strip(" -"):
            return None
        words.append(match.group().lower())
        position = match.end()
    return words if words and not text[position:].strip() else None


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number. ``about`` in front or ``or so`` after make it
    inexact."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    body = text.strip()
    exact = True
    for word in APPROXIMATE:
        if body.lower().startswith(word) and body.lower() != word:
            body, exact = body[len(word) :].lstrip(), False
            break
    after = re.search(r"\s+(?:or so|odd)$", body, re.IGNORECASE)
    if after is not None:
        body, exact = body[: after.start()], False
    sign = Decimal(1)
    for word in NEGATIVE:
        if body.lower().startswith(word) and body.lower() != word:
            body, sign = body[len(word) :].lstrip(), Decimal(-1)
            break
    words = _words(body)
    if words is None:
        raise ValueError(f"{MODULE}: text: {text!r} is not an English number")
    value = _read(words, text)
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return ParsedNumber(_integral(sign * value), exact, text[start:end], start, end)


def _runs(text: str) -> list[list[re.Match[str]]]:
    """Tokens joined only by spaces or hyphens, in order."""
    runs: list[list[re.Match[str]]] = []
    for match in TOKEN.finditer(text):
        if (
            runs
            and not JOINER.sub("", text[runs[-1][-1].end() : match.start()])
            and (match.start() > runs[-1][-1].end())
        ):
            runs[-1].append(match)
        else:
            runs.append([match])
    return runs


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text, each the longest run of words that reads as one.

    A bare ``one`` after a determiner (the one, no one) is a pronoun and is not found.
    """
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    found: list[ParsedNumber] = []
    for run in _runs(text):
        index = 0
        while index < len(run):
            for end in range(len(run), index, -1):
                pieces = run[index:end]
                words = [piece.group().lower() for piece in pieces]
                try:
                    value = _read(words, text)
                except ValueError:
                    continue
                start, stop = pieces[0].start(), pieces[-1].end()
                if words == ["one"] and PRONOUN_BEFORE.search(text[:start]):
                    break
                before = text[:start].rstrip().lower()
                exact = not before.endswith(APPROXIMATE) and not APPROXIMATE_AFTER.match(
                    text[stop:]
                )
                found.append(ParsedNumber(_integral(value), exact, text[start:stop], start, stop))
                index = end - 1
                break
            index += 1
    return tuple(found)


__all__ = ["extract", "parse"]
