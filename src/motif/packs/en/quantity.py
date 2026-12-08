"""English measured amounts: ``2.5 kg``, ``30 square metres``, ``12 pounds``, ``20 percent``."""

import re

from motif.agent.contracts import ParsedQuantity
from motif.packs.en import number

MODULE = "packs/en/quantity.py"
# Unit words, matched in any case; British and American spellings. "ton" and "gallon" are left
# out: their size differs between the US and the UK.
WORDS = {
    "kilograms": "kg",
    "kilogram": "kg",
    "kilos": "kg",
    "kilo": "kg",
    "milligrams": "mg",
    "milligram": "mg",
    "grams": "g",
    "gram": "g",
    "tonnes": "t",
    "tonne": "t",
    "metric tons": "t",
    "metric ton": "t",
    "square kilometres": "km2",
    "square kilometre": "km2",
    "square kilometers": "km2",
    "square kilometer": "km2",
    "square metres": "m2",
    "square metre": "m2",
    "square meters": "m2",
    "square meter": "m2",
    "square feet": "[sft_i]",
    "square foot": "[sft_i]",
    "kilometres": "km",
    "kilometre": "km",
    "kilometers": "km",
    "kilometer": "km",
    "centimetres": "cm",
    "centimetre": "cm",
    "centimeters": "cm",
    "centimeter": "cm",
    "millimetres": "mm",
    "millimetre": "mm",
    "millimeters": "mm",
    "millimeter": "mm",
    "metres": "m",
    "metre": "m",
    "meters": "m",
    "meter": "m",
    "millilitres": "mL",
    "millilitre": "mL",
    "milliliters": "mL",
    "milliliter": "mL",
    "litres": "L",
    "litre": "L",
    "liters": "L",
    "liter": "L",
    "pounds": "[lb_av]",
    "pound": "[lb_av]",
    "ounces": "[oz_av]",
    "ounce": "[oz_av]",
    "miles": "[mi_i]",
    "mile": "[mi_i]",
    "feet": "[ft_i]",
    "foot": "[ft_i]",
    "inches": "[in_i]",
    "inch": "[in_i]",
    "percent": "%",
    "per cent": "%",
}
# Unit symbols, matched as written.
SYMBOLS = {
    "kg": "kg",
    "mg": "mg",
    "g": "g",
    "t": "t",
    "km²": "km2",
    "km2": "km2",
    "m²": "m2",
    "m2": "m2",
    "sq m": "m2",
    "sq ft": "[sft_i]",
    "km": "km",
    "cm": "cm",
    "mm": "mm",
    "m": "m",
    "mL": "mL",
    "ml": "mL",
    "L": "L",
    "l": "L",
    "lbs": "[lb_av]",
    "lb": "[lb_av]",
    "oz": "[oz_av]",
    "mi": "[mi_i]",
    "ft": "[ft_i]",
    "in": "[in_i]",
    "%": "%",
}
UNIT = re.compile(
    "(?:" + "|".join(re.escape(word) for word in sorted(WORDS, key=len, reverse=True)) + ")$",
    re.IGNORECASE,
)


def _unit(body: str) -> tuple[str, str] | None:
    """The unit at the end of ``body`` as (spelling, code): words first, then symbols."""
    word = UNIT.search(body)
    if word is not None and (word.start() == 0 or not body[word.start() - 1].isalpha()):
        return word.group(), WORDS[word.group().lower()]
    for symbol in sorted(SYMBOLS, key=len, reverse=True):
        if body.endswith(symbol) and not body[: -len(symbol)][-1:].isalpha():
            return symbol, SYMBOLS[symbol]
    return None


def parse(text: str) -> ParsedQuantity:
    """Read the whole text as a number followed by a unit of measure."""
    if not isinstance(text, str):
        raise ValueError(f"{MODULE}: text: must be a string")
    body = text.strip()
    found = _unit(body)
    if found is None:
        raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
    spelling, unit = found
    count = body[: -len(spelling)]
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}") from None
    start = len(text) - len(text.lstrip())
    return ParsedQuantity(reading.value, unit, reading.exact, body, start, start + len(body))


__all__ = ["parse"]
