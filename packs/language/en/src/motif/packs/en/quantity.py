"""English quantities for ``quantity.parse``: a number and a unit word or symbol."""

import re
from decimal import Decimal
from types import MappingProxyType

from motif.agent.contracts import ParsedQuantity
from motif.agent.contracts.number import search
from motif.packs.en import number
from motif.packs.en._shared.digits import ascii_digits
from motif.packs.en._shared.limits import value_text
from motif.packs.en._shared.text import one_of

MODULE = "packs/en/quantity.py"
WORDS = MappingProxyType(
    {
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
)
SYMBOLS = MappingProxyType(
    {
        "kg": "kg",
        "km²": "km2",
        "km2": "km2",
        "m²": "m2",
        "m2": "m2",
        "km": "km",
        "cm": "cm",
        "lbs": "[lb_av]",
        "lb": "[lb_av]",
        "oz": "[oz_av]",
        "mi": "[mi_i]",
        "ft": "[ft_i]",
        "in": "[in_i]",
        "%": "%",
    }
)
CASED_SYMBOLS = MappingProxyType(
    {
        "mg": "mg",
        "mm": "mm",
        "ml": "mL",
        "mL": "mL",
        "g": "g",
        "t": "t",
        "m": "m",
        "L": "L",
        "l": "L",
    }
)
SYMBOL_ORDER = tuple(sorted((*SYMBOLS, *CASED_SYMBOLS), key=len, reverse=True))
SQUARE = MappingProxyType({"ft": "[sft_i]", "km": "km2", "m": "m2"})
ARTICLES = frozenset({"a", "an"})
NOT_AFTER_LETTER = r"(?<![^\W0-9_])"
UNIT = re.compile(rf"{NOT_AFTER_LETTER}(?:{one_of(WORDS)})$", re.IGNORECASE)
SQUARE_UNIT = re.compile(rf"{NOT_AFTER_LETTER}sq\.?\s*(?P<unit>{'|'.join(SQUARE)})$", re.IGNORECASE)


def _symbol(body: str) -> tuple[str, str] | None:
    for symbol in SYMBOL_ORDER:
        tail = body[-len(symbol) :]
        same = tail == symbol if symbol in CASED_SYMBOLS else tail.lower() == symbol
        if same and not body[-len(symbol) - 1 : -len(symbol)].isalpha():
            return tail, CASED_SYMBOLS.get(symbol) or SYMBOLS[symbol]
    return None


def _unit(body: str) -> tuple[str, str] | None:
    word = search(UNIT, body, len(body))
    if word is not None:
        return word.group(), WORDS[word.group().lower()]
    square = search(SQUARE_UNIT, body, len(body))
    if square is not None:
        return square.group(), SQUARE[square.group("unit").lower()]
    return _symbol(body)


def parse(text: str) -> ParsedQuantity:
    """``a`` or ``an`` before the unit counts one; a final full stop may close an abbreviation."""
    text = value_text(MODULE, "text", text)
    text = ascii_digits(text)
    body = text.strip()
    found = _unit(body[:-1] if body.endswith(".") else body)
    if found is None:
        raise ValueError(f"{MODULE}: text: {text!r} ends in no known unit")
    spelling, unit = found
    count = body[: body.rindex(spelling)]
    start = len(text) - len(text.lstrip())
    if count.strip().lower() in ARTICLES:
        return ParsedQuantity(Decimal(1), unit, True, body, start, start + len(body))
    try:
        reading = number.parse(count)
    except ValueError:
        raise ValueError(f"{MODULE}: text: {text!r} has no number before {spelling!r}") from None
    return ParsedQuantity(reading.value, unit, reading.exact, body, start, start + len(body))


__all__ = ["parse"]
