"""Japanese quantities for ``quantity.parse``: a number and a unit word or symbol."""

import unicodedata
from types import MappingProxyType

from motif.agent.contracts import ParsedQuantity
from motif.packs.ja import number
from motif.packs.ja._shared.limits import value_text

MODULE = "packs/ja/quantity.py"
UNITS = MappingProxyType(
    {
        "キログラム": "kg",
        "kg": "kg",
        "グラム": "g",
        "g": "g",
        "ミリグラム": "mg",
        "mg": "mg",
        "トン": "t",
        "キロメートル": "km",
        "km": "km",
        "メートル": "m",
        "m": "m",
        "センチメートル": "cm",
        "センチ": "cm",
        "cm": "cm",
        "ミリメートル": "mm",
        "mm": "mm",
        "平方キロメートル": "km2",
        "km2": "km2",
        "平方メートル": "m2",
        "平米": "m2",
        "m2": "m2",
        "ヘクタール": "har",
        "リットル": "L",
        "L": "L",
        "l": "L",
        "ミリリットル": "mL",
        "ml": "mL",
        "mL": "mL",
        "cc": "cm3",
        "パーセント": "%",
        "%": "%",
    }
)
SHORTENED = MappingProxyType(
    {"キロ": "kilograms or kilometres", "ミリ": "millimetres or millilitres"}
)
CASELESS = frozenset({"kg", "km", "cm", "km2", "cc"})
LONGEST = 2 * max(map(len, (*UNITS, *SHORTENED)))
APPROXIMATE_AFTER = ("前後", "程度", "ほど", "くらい", "ぐらい", "強", "弱")


def _folded(spelling: str) -> str:
    folded = unicodedata.normalize("NFKC", spelling)
    return folded.lower() if folded.lower() in CASELESS else folded


def _unit_suffix(body: str) -> tuple[str, str] | None:
    for size in range(min(LONGEST, len(body)), 0, -1):
        folded = _folded(body[-size:])
        if folded in UNITS or folded in SHORTENED:
            return body[-size:], folded
    return None


def _without_ending(body: str) -> tuple[str, bool]:
    for word in APPROXIMATE_AFTER:
        if body.endswith(word):
            return body[: -len(word)].rstrip(), True
    return body, False


def parse(text: str) -> ParsedQuantity:
    """Symbols such as ㎏ and ㌔ count as their letters; キロ and ミリ alone name no one unit."""
    text = value_text(MODULE, "text", text)
    body = text.strip()
    start = len(text) - len(text.lstrip())
    core, after = _without_ending(body)
    suffix = _unit_suffix(core)
    if suffix is None:
        raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
    spelling, folded = suffix
    if folded in SHORTENED:
        raise ValueError(
            f"{MODULE}: text: {text!r} ends in {spelling!r}, which can mean {SHORTENED[folded]}"
        )
    count = core[: -len(spelling)]
    if not count.strip() or (count[-1:].isascii() and count[-1:].isalpha()):
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}")
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number in {count!r}") from None
    exact = reading.exact and not after
    return ParsedQuantity(reading.value, UNITS[folded], exact, body, start, start + len(body))


__all__ = ["parse"]
