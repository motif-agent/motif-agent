"""English numbers for ``number.parse`` and ``number.extract``: digits and number words."""

import re
from dataclasses import dataclass
from decimal import Decimal, localcontext
from types import MappingProxyType

from tystio.agent.contracts import ParsedNumber
from tystio.agent.contracts.number import PRECISION, WINDOW, normalize, search
from tystio.packs._shared.digits import ascii_digits
from tystio.packs._shared.limits import running_text, value_text
from tystio.packs.en._walk import ARTICLES, DOZEN, HALF, HUNDRED, ONES, SCALES, TENS, walk

MODULE = "packs/en/number.py"
MAX_RUN = 32
APPROXIMATE = (
    "approximately",
    "approx.",
    "approx",
    "about",
    "around",
    "roughly",
    "nearly",
    "almost",
    "circa",
    "some",
    "~",
)
APPROXIMATE_AFTER = re.compile(r"(?:\s*or so|[\s-]*odd)\b", re.IGNORECASE)
APPROXIMATE_ENDINGS = ("or so", "odd")
CURRENCIES = "$€£¥"
SUFFIXES = MappingProxyType({"k": 10**3, "m": 10**6, "mn": 10**6, "bn": 10**9, "tn": 10**12})
SUFFIX = re.compile(r"(?:k|mn|m|bn|tn)(?![^\W0-9_])", re.IGNORECASE)
METRES = "m"
SUFFIXED = re.compile(r"(?P<number>.*[0-9])(?P<suffix>k|mn|m|bn|tn)", re.IGNORECASE | re.DOTALL)
NEGATIVE = ("minus", "negative", "-", "−")
SIGN_BEFORE = re.compile(
    rf"(?:(?<![^\W_])[-−]|\b(?:minus|negative)\s+)[{re.escape(CURRENCIES)}]?$", re.IGNORECASE
)
PRONOUN_BEFORE = re.compile(
    r"(?:\b(?:the|this|that|no|any|every|each|which|some)\s+|\bno-)$", re.IGNORECASE
)
VAGUE_BEFORE = re.compile(r"\b(?:several|few|couple(?:\s+of)?)\s+$", re.IGNORECASE)
SCALE_WORDS = frozenset({HUNDRED, *SCALES})
ORDINAL_AFTER = re.compile(
    r"-(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth"
    r"|(?:thir|four|fif|six|seven|eigh|nine)teenth|(?:twen|thir|for|fif|six|seven|eigh|nine)tieth"
    r"|(?:hundred|thousand|million|billion|trillion)th|half|halves|quarter)s?(?![^\W0-9_])",
    re.IGNORECASE,
)
ARABIC = (
    r"(?>[0-9]{1,3}(?:,[0-9]{3})+(?![0-9])|[0-9]+)(?>\.[0-9]+)?(?!\.[0-9])"
    r"(?!(?:st|nd|rd|th)(?![^\W0-9_]))"
)
WORDS = "|".join(
    sorted((*ONES, *TENS, HUNDRED, DOZEN, *SCALES, *ARTICLES, "and", HALF), key=len, reverse=True)
)
TOKEN = re.compile(
    rf"(?<![\w.])(?<![^\W0-9_]-)(?P<arabic>{ARABIC})|(?<![\w.,])(?P<word>(?:{WORDS}))(?!\w)",
    re.IGNORECASE,
)
JOINER = re.compile(r"[\s-]+")


def _words(text: str) -> list[str] | None:
    words: list[str] = []
    position = 0
    for match in TOKEN.finditer(text):
        if text[position : match.start()].strip(" -"):
            return None
        words.append(match.group().lower())
        position = match.end()
    return words if words and not text[position:].strip() else None


def _starts_with_word(body: str, word: str) -> bool:
    rest = body[len(word) :]
    if not body.lower().startswith(word) or not rest.strip():
        return False
    return not word[-1].isalpha() or rest[0].isspace()


def _without_ending(body: str) -> tuple[str, bool]:
    lowered = body.lower()
    for word in APPROXIMATE_ENDINGS:
        if lowered.endswith(word) and body[: -len(word)][-1:] in (" ", "-"):
            return body[: -len(word)].rstrip(), True
    return body, False


def _multiplier(suffix: str, *, currency: bool) -> int | None:
    """What a suffix glued to digits multiplies by; None for a bare ``m``, metres or million."""
    if suffix == METRES and not currency:
        return None
    return SUFFIXES[suffix.lower()]


def _scaled(text: str, body: str) -> tuple[str, int]:
    """The body without a leading currency symbol or a glued 5k, bn or $1.5m suffix."""
    currency = body[:1] in CURRENCIES and body[1:].strip() != ""
    if currency:
        body = body[1:].lstrip()
    suffixed = SUFFIXED.fullmatch(body)
    if suffixed is None:
        return body, 1
    multiplier = _multiplier(suffixed["suffix"], currency=currency)
    if multiplier is None:
        raise ValueError(f"{MODULE}: text: {text!r} may be metres or million")
    return suffixed["number"], multiplier


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; ``about`` or ``or so`` make it inexact."""
    text = value_text(MODULE, "text", text)
    text = ascii_digits(text)
    body = text.strip()
    exact = True
    for word in APPROXIMATE:
        if _starts_with_word(body, word):
            body, exact = body[len(word) :].lstrip(), False
            break
    body, after = _without_ending(body)
    sign = Decimal(1)
    for word in NEGATIVE:
        if _starts_with_word(body, word):
            body, sign = body[len(word) :].lstrip(), Decimal(-1)
            break
    body, scale = _scaled(text, body)
    words = _words(body)
    if words is None:
        raise ValueError(f"{MODULE}: text: {text!r} is not an English number")
    with localcontext(prec=PRECISION):
        walked = walk(words)
        if walked.problem:
            raise ValueError(f"{MODULE}: text: {text!r} {walked.problem}")
        value = walked.value * scale
        start = len(text) - len(text.lstrip())
        end = len(text.rstrip())
        return ParsedNumber(
            normalize(sign * value), exact and not after, text[start:end], start, end
        )


def _runs(text: str) -> list[list[re.Match[str]]]:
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


def _approximate_before(text: str, start: int) -> bool:
    low = max(0, start - WINDOW)
    before = text[low:start].rstrip().rstrip(CURRENCIES).rstrip()
    end = low + len(before)
    lowered = before.lower()
    for word in APPROXIMATE:
        begin = end - len(word)
        if lowered.endswith(word) and not (word[0].isalpha() and text[begin - 1 : begin].isalpha()):
            return True
    return False


@dataclass(frozen=True)
class _Suffixed:
    stop: int
    value: Decimal


def _suffixed(text: str, start: int, stop: int, value: Decimal) -> _Suffixed | None:
    suffix = SUFFIX.match(text, stop)
    if suffix is None:
        return _Suffixed(stop, value)
    currency = start > 0 and text[start - 1] in CURRENCIES
    multiplier = _multiplier(suffix.group(), currency=currency)
    if multiplier is None:
        return None
    return _Suffixed(suffix.end(), value * multiplier)


def _reading(
    text: str, span: tuple[int, int], value: Decimal, after: int | None
) -> ParsedNumber | None:
    start, stop = span
    if ORDINAL_AFTER.match(text, stop):
        return None
    suffixed = _suffixed(text, start, stop, value)
    if suffixed is None:
        return None
    stop, value = suffixed.stop, suffixed.value
    sign = search(SIGN_BEFORE, text, start)
    if sign is not None and (after is None or text[after : sign.start()].strip()):
        start, value = sign.start(), -value
    exact = not _approximate_before(text, start) and not APPROXIMATE_AFTER.match(text, stop)
    return ParsedNumber(normalize(value), exact, text[start:stop], start, stop)


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; pronoun ``one`` and vague ``several hundred`` are skipped."""
    text = running_text(MODULE, "text", text)
    text = ascii_digits(text)
    found: list[ParsedNumber] = []
    with localcontext(prec=PRECISION):
        for run in _runs(text):
            words = [match.group().lower() for match in run]
            index = 0
            while index < len(run):
                walked = walk(words[index : index + MAX_RUN])
                longest, value = walked.length, walked.value
                if longest == 0:
                    index += 1
                    continue
                start, stop = run[index].start(), run[index + longest - 1].end()
                index += longest
                pronoun = longest == 1 and words[index - 1] == "one"
                if pronoun and search(PRONOUN_BEFORE, text, start):
                    continue
                if words[index - longest] in SCALE_WORDS and search(VAGUE_BEFORE, text, start):
                    continue
                after = found[-1].end if found else None
                reading = _reading(text, (start, stop), value, after)
                if reading is not None:
                    found.append(reading)
    return tuple(found)


__all__ = ["extract", "parse"]
