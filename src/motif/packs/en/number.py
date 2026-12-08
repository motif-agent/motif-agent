import re
from collections.abc import Sequence
from decimal import Decimal, localcontext
from types import MappingProxyType

from motif.agent.contracts import ParsedNumber

MODULE = "packs/en/number.py"
MAX_DIGITS = 40
PRECISION = 2 * MAX_DIGITS
MAX_RUN = 32
WINDOW = 32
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
NEGATIVE = ("minus", "negative", "-", "−")
SIGN_BEFORE = re.compile(r"(?:(?<![^\W_])[-−]|\b(?:minus|negative)\s+)$", re.IGNORECASE)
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
WORDS = "|".join(sorted((*ONES, *TENS, HUNDRED, *SCALES, *ARTICLES, "and"), key=len, reverse=True))
TOKEN = re.compile(
    rf"(?<![\w.])(?<![^\W\d_]-)(?P<arabic>{ARABIC})|(?<![\w.,])(?P<word>(?:{WORDS}))(?!\w)",
    re.IGNORECASE,
)
JOINER = re.compile(r"[\s-]+")


def _integral(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value.normalize()


def _arabic(word: str) -> Decimal | None:
    if len(word) - word.count(",") - word.count(".") > MAX_DIGITS:
        return None
    return Decimal(word.replace(",", ""))


def _walk(words: Sequence[str]) -> tuple[int, Decimal, str]:
    """The longest prefix that reads as one number, its value, and why reading stopped there."""
    total = small = Decimal(0)
    last, last_scale = "", 10**15
    longest, value = 0, Decimal(0)
    for index, word in enumerate(words):
        following = words[index + 1] if index + 1 < len(words) else ""
        complete = True
        if word == "and":
            if last not in ("hundred", "scale") or not (following in ONES or following in TENS):
                return longest, value, "has a misplaced 'and'"
            complete = False
        elif word in ARTICLES:
            if last or not (following == HUNDRED or following in SCALES):
                return longest, value, f"has a misplaced {word!r}"
            small, last, complete = Decimal(1), "article", False
        elif word in ONES:
            if last in ("ones", "arabic", "article") or (last == "tens" and ONES[word] >= 10):
                return longest, value, "has two numbers in a row"
            small, last = small + ONES[word], "ones"
        elif word in TENS:
            if last in ("ones", "tens", "arabic", "article"):
                return longest, value, "has two numbers in a row"
            small, last = small + TENS[word], "tens"
        elif word == HUNDRED:
            if last not in ("ones", "article", "arabic", "") or small >= 100:
                return longest, value, "misplaces 'hundred'"
            small, last = (small if last else Decimal(1)) * 100, "hundred"
        elif word in SCALES:
            scale = SCALES[word]
            if scale >= last_scale or last == "scale":
                return longest, value, f"misplaces {word!r}"
            total += (small if last else Decimal(1)) * scale
            small, last, last_scale = Decimal(0), "scale", scale
        else:
            rest = words[index + 1 :]
            if last and not (last == "scale" and any(w == HUNDRED or w in SCALES for w in rest)):
                return longest, value, "has two numbers in a row"
            reading = _arabic(word)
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
            _integral(sign * value), exact and not after, text[start:end], start, end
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


def _reading(
    text: str, span: tuple[int, int], value: Decimal, after: int | None
) -> ParsedNumber | None:
    start, stop = span
    if ORDINAL_AFTER.match(text, stop):
        return None
    sign = SIGN_BEFORE.search(text, max(after or 0, start - WINDOW), start)
    if sign is not None and (after is None or text[after : sign.start()].strip()):
        start, value = sign.start(), -value
    exact = not _approximate_before(text, start) and not APPROXIMATE_AFTER.match(text, stop)
    return ParsedNumber(_integral(value), exact, text[start:stop], start, stop)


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
                if pronoun and PRONOUN_BEFORE.search(text, max(0, start - WINDOW), start):
                    continue
                after = found[-1].end if found else None
                reading = _reading(text, (start, stop), value, after)
                if reading is not None:
                    found.append(reading)
    return tuple(found)


__all__ = ["extract", "parse"]
