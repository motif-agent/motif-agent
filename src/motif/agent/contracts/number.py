import re
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

from motif.agent.contracts._checks import require_decimal, require_flag, require_span

MODULE = "contracts/number.py"
MAX_DIGITS = 40
PRECISION = 2 * MAX_DIGITS
WINDOW = 32
NUMERAL = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


@dataclass(frozen=True)
class ParsedNumber:
    value: Decimal
    exact: bool
    text: str
    start: int
    end: int

    def __post_init__(self) -> None:
        require_decimal(MODULE, "value", self.value)
        require_flag(MODULE, "exact", self.exact)
        require_span(MODULE, self.text, self.start, self.end)

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": str(self.value),
            "exact": self.exact,
            "text": self.text,
            "start": self.start,
            "end": self.end,
        }


def _require_count(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{MODULE}: {field}: must be a positive integer")
    return value


def convert(numeral: str, *, max_digits: int = MAX_DIGITS) -> Decimal | None:
    """Digits with optional thousands commas and a decimal point; ``None`` past ``max_digits``."""
    _require_count("max_digits", max_digits)
    if not isinstance(numeral, str) or not NUMERAL.fullmatch(numeral):
        raise ValueError(f"{MODULE}: numeral: {numeral!r} is not digits such as 1,234.5")
    if len(numeral) - numeral.count(",") - numeral.count(".") > max_digits:
        return None
    return Decimal(numeral.replace(",", ""))


def normalize(value: Decimal) -> Decimal:
    """Whole values under ``PRECISION`` digits get exponent 0; others get their shortest form."""
    require_decimal(MODULE, "value", value)
    with localcontext(prec=PRECISION):
        if value.adjusted() >= PRECISION:
            return value.normalize()
        if value == value.to_integral_value():
            return value.quantize(Decimal(1))
        return value.normalize()


def search(
    pattern: re.Pattern[str], text: str, end: int, *, window: int = WINDOW
) -> re.Match[str] | None:
    """``pattern`` searched in the ``window`` characters before ``end``; anchor it with ``$``."""
    if not isinstance(pattern, re.Pattern) or not isinstance(text, str):
        raise ValueError(f"{MODULE}: pattern: give a compiled pattern and the text to search")
    _require_count("window", window)
    if isinstance(end, bool) or not isinstance(end, int) or not 0 <= end <= len(text):
        raise ValueError(f"{MODULE}: end: must be a position in the text")
    return pattern.search(text, max(0, end - window), end)


__all__ = [
    "MAX_DIGITS",
    "PRECISION",
    "WINDOW",
    "ParsedNumber",
    "convert",
    "normalize",
    "search",
]
