"""Chinese quantities for ``quantity.parse``: a number and a unit, or 百分之 and a number."""

from types import MappingProxyType

from motif.agent.contracts import ParsedQuantity
from motif.packs.zh import number
from motif.packs.zh._shared.limits import value_text

MODULE = "packs/zh/quantity.py"
PERCENT = "百分之"
UNITS = MappingProxyType(
    {
        "公斤": "kg",
        "千克": "kg",
        "kg": "kg",
        "㎏": "kg",
        "毫克": "mg",
        "mg": "mg",
        "㎎": "mg",
        "克": "g",
        "g": "g",
        "吨": "t",
        "噸": "t",
        "平方公里": "km2",
        "平方千米": "km2",
        "km2": "km2",
        "km²": "km2",
        "公里": "km",
        "千米": "km",
        "km": "km",
        "㎞": "km",
        "平方米": "m2",
        "平米": "m2",
        "㎡": "m2",
        "m2": "m2",
        "m²": "m2",
        "厘米": "cm",
        "公分": "cm",
        "cm": "cm",
        "㎝": "cm",
        "毫米": "mm",
        "mm": "mm",
        "㎜": "mm",
        "米": "m",
        "m": "m",
        "毫升": "mL",
        "ml": "mL",
        "mL": "mL",
        "㎖": "mL",
        "升": "L",
        "L": "L",
        "l": "L",
        "%": "%",
        "％": "%",
    }
)
SPELLINGS = tuple(sorted(UNITS, key=len, reverse=True))
CASED = frozenset({"mg", "mm", "ml", "mL"})
APPROXIMATE_AFTER = ("左右", "上下")


def _unit(body: str) -> tuple[str, str] | None:
    for spelling in SPELLINGS:
        tail = body[-len(spelling) :]
        folded = len(spelling) > 1 and spelling.isascii() and spelling not in CASED
        if tail == spelling or (folded and tail.lower() == spelling.lower()):
            return tail, UNITS[spelling]
    return None


def _without_ending(body: str) -> tuple[str, bool]:
    for word in APPROXIMATE_AFTER:
        if body.endswith(word):
            return body[: -len(word)].rstrip(), True
    return body, False


def parse(text: str) -> ParsedQuantity:
    """A number with a unit, or 百分之 and a number; 左右 or 上下 after make it inexact."""
    text = value_text(MODULE, "text", text)
    body = text.strip()
    start = len(text) - len(text.lstrip())
    core, after = _without_ending(body)
    if core.startswith(PERCENT):
        count, unit = core[len(PERCENT) :], "%"
    else:
        found = _unit(core)
        if found is None:
            raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
        spelling, unit = found
        count = core[: -len(spelling)]
        if count[-1:].isascii() and count[-1:].isalpha():
            raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}")
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number in {count!r}") from None
    exact = reading.exact and not after
    return ParsedQuantity(reading.value, unit, exact, body, start, start + len(body))


__all__ = ["parse"]
