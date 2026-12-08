import re
from collections.abc import Sequence
from decimal import Decimal, localcontext
from types import MappingProxyType

from motif.agent.contracts import ParsedNumber
from motif.agent.contracts.number import MAX_DIGITS, PRECISION, WINDOW, convert, normalize, search

MODULE = "packs/en/number.py"
MAX_RUN = 32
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
HALF = "half"
SCALES = MappingProxyType(
    {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
)
ARTICLES = frozenset({"a", "an"})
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
    "~",
)
APPROXIMATE_AFTER = re.compile(r"\s*(?:or so|odd)\b", re.IGNORECASE)
APPROXIMATE_ENDINGS = ("or so", "odd")
CURRENCIES = "$€£¥"
SUFFIXES = MappingProxyType({"k": 10**3, "m": 10**6, "mn": 10**6, "bn": 10**9, "tn": 10**12})
SUFFIX = re.compile(r"(?:k|mn|m|bn|tn)(?![^\W\d_])", re.IGNORECASE)
NEGATIVE = ("minus", "negative", "-", "−")
SIGN_BEFORE = re.compile(
    rf"(?:(?<![^\W_])[-−]|\b(?:minus|negative)\s+)[{re.escape(CURRENCIES)}]?$", re.IGNORECASE
)
PRONOUN_BEFORE = re.compile(
    r"(?:\b(?:the|this|that|no|any|every|each|which|some)\s+|\bno-)$", re.IGNORECASE
)
ORDINAL_AFTER = re.compile(
    r"-(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth"
    r"|(?:thir|four|fif|six|seven|eigh|nine)teenth|(?:twen|thir|for|fif|six|seven|eigh|nine)tieth"
    r"|(?:hundred|thousand|million|billion|trillion)th|half|halves|quarter)s?(?![^\W\d_])",
    re.IGNORECASE,
)
ARABIC = r"(?>\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?>\.\d+)?(?!\.\d)(?!(?:st|nd|rd|th)(?![^\W\d_]))"
WORDS = "|".join(
    sorted((*ONES, *TENS, HUNDRED, *SCALES, *ARTICLES, "and", HALF), key=len, reverse=True)
)
TOKEN = re.compile(
    rf"(?<![\w.])(?<![^\W\d_]-)(?P<arabic>{ARABIC})|(?<![\w.,])(?P<word>(?:{WORDS}))(?!\w)",
    re.IGNORECASE,
)
JOINER = re.compile(r"[\s-]+")


def _walk(words: Sequence[str]) -> tuple[int, Decimal, str]:
    """The longest prefix that reads as one number, its value, and why reading stopped there."""
    total = small = Decimal(0)
    last, last_scale, before = "", 10**15, ""
    longest, value = 0, Decimal(0)
    for index, word in enumerate(words):
        following = words[index + 1] if index + 1 < len(words) else ""
        complete = True
        if word == "and":
            halved = list(words[index + 1 : index + 3]) == ["a", HALF]
            if halved and last in ("ones", "tens", "arabic", "hundred", "scale"):
                before, last = last, "and"
            elif last not in ("hundred", "scale") or not (following in ONES or following in TENS):
                return longest, value, "has a misplaced 'and'"
            complete = False
        elif word == HALF:
            if last != "and a":
                return longest, value, "has a misplaced 'half'"
            if before == "scale":
                total, last = total + Decimal(last_scale) / 2, "half"
            elif before == "hundred":
                small, last = small + 50, "half"
            else:
                small, last = small + Decimal("0.5"), "fraction"
        elif word in ARTICLES and last == "and":
            last, complete = "and a", False
        elif word in ARTICLES:
            if last or not (following == HUNDRED or following in SCALES):
                return longest, value, f"has a misplaced {word!r}"
            small, last, complete = Decimal(1), "article", False
        elif word in ONES:
            if last in ("ones", "arabic", "article", "half", "fraction") or (
                last == "tens" and ONES[word] >= 10
            ):
                return longest, value, "has two numbers in a row"
            small, last = small + ONES[word], "ones"
        elif word in TENS:
            if last in ("ones", "tens", "arabic", "article", "half", "fraction"):
                return longest, value, "has two numbers in a row"
            small, last = small + TENS[word], "tens"
        elif word == HUNDRED:
            if last not in ("ones", "article", "arabic", "") or small >= 100:
                return longest, value, "misplaces 'hundred'"
            small, last = (small if last else Decimal(1)) * 100, "hundred"
        elif word in SCALES:
            scale = SCALES[word]
            if scale >= last_scale or last in ("scale", "half"):
                return longest, value, f"misplaces {word!r}"
            total += (small if last else Decimal(1)) * scale
            small, last, last_scale = Decimal(0), "scale", scale
        else:
            rest = words[index + 1 :]
            if last and not (last == "scale" and any(w == HUNDRED or w in SCALES for w in rest)):
                return longest, value, "has two numbers in a row"
            reading = convert(word)
            if reading is None:
                return longest, value, f"has more than {MAX_DIGITS} digits"
            small, complete, last = reading, last != "scale", "arabic"
        if complete:
            longest, value = index + 1, total + small
    return longest, value, ""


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
        if lowered.endswith(word) and body[: -len(word)][-1:].isspace():
            return body[: -len(word)].rstrip(), True
    return body, False


def parse(text: str) -> ParsedNumber:
    """Read the whole text as one number; ``about`` or ``or so`` make it inexact."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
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
    words = _words(body)
    if words is None:
        raise ValueError(f"{MODULE}: text: {text!r} is not an English number")
    with localcontext(prec=PRECISION):
        _, value, problem = _walk(words)
        if problem:
            raise ValueError(f"{MODULE}: text: {text!r} {problem}")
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


def _suffixed(text: str, start: int, stop: int, value: Decimal) -> tuple[int, Decimal, bool]:
    suffix = SUFFIX.match(text, stop)
    if suffix is None:
        return stop, value, True
    if start > 0 and text[start - 1] in CURRENCIES:
        return suffix.end(), value * SUFFIXES[suffix.group().lower()], True
    return stop, value, suffix.group().lower() == "m"


def _reading(
    text: str, span: tuple[int, int], value: Decimal, after: int | None
) -> ParsedNumber | None:
    start, stop = span
    if ORDINAL_AFTER.match(text, stop):
        return None
    stop, value, plain = _suffixed(text, start, stop, value)
    sign = search(SIGN_BEFORE, text, start)
    if sign is not None and (after is None or text[after : sign.start()].strip()):
        start, value = sign.start(), -value
    exact = (
        plain and not _approximate_before(text, start) and not APPROXIMATE_AFTER.match(text, stop)
    )
    return ParsedNumber(normalize(value), exact, text[start:stop], start, stop)


def extract(text: str) -> tuple[ParsedNumber, ...]:
    """Find numbers in running text; a pronoun ``one`` (the one, no one) is skipped."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    found: list[ParsedNumber] = []
    with localcontext(prec=PRECISION):
        for run in _runs(text):
            words = [match.group().lower() for match in run]
            index = 0
            while index < len(run):
                longest, value, _ = _walk(words[index : index + MAX_RUN])
                if longest == 0:
                    index += 1
                    continue
                start, stop = run[index].start(), run[index + longest - 1].end()
                index += longest
                pronoun = longest == 1 and words[index - 1] == "one"
                if pronoun and search(PRONOUN_BEFORE, text, start):
                    continue
                after = found[-1].end if found else None
                reading = _reading(text, (start, stop), value, after)
                if reading is not None:
                    found.append(reading)
    return tuple(found)


__all__ = ["extract", "parse"]
