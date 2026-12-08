import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from motif.agent.contracts._checks import require_decimal, require_flag, require_span

MODULE = "contracts/quantity.py"
UNIT = re.compile(r"^\S+$")


@dataclass(frozen=True)
class ParsedQuantity:
    """A measured amount read from text. ``unit`` is a UCUM code such as ``kg`` or ``m2``."""

    value: Decimal
    unit: str
    exact: bool
    text: str
    start: int
    end: int

    def __post_init__(self) -> None:
        require_decimal(MODULE, "value", self.value)
        if not isinstance(self.unit, str) or not UNIT.fullmatch(self.unit):
            raise ValueError(f"{MODULE}: unit: must be a unit code without spaces")
        require_flag(MODULE, "exact", self.exact)
        require_span(MODULE, self.text, self.start, self.end)

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": str(self.value),
            "unit": self.unit,
            "exact": self.exact,
            "text": self.text,
            "start": self.start,
            "end": self.end,
        }


__all__ = ["ParsedQuantity"]
