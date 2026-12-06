from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from motif.agent.contracts._checks import require_decimal, require_flag, require_span

MODULE = "contracts/number.py"


@dataclass(frozen=True)
class ParsedNumber:
    """A number read from text in any language, such as ``삼억 오천만`` or ``叁亿伍仟万``."""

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


__all__ = ["ParsedNumber"]
