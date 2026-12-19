import re
from dataclasses import dataclass
from decimal import Decimal

from tystio.agent.contracts._checks import require_decimal, require_span
from tystio.agent.kernel.checks import require_flag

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


__all__ = ["ParsedQuantity"]
