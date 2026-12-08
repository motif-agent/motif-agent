from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, get_args

from motif.agent.contracts._checks import require_date, require_span

MODULE = "contracts/date.py"
Precision = Literal["day", "month", "year"]
PRECISIONS = frozenset(get_args(Precision))


@dataclass(frozen=True)
class ParsedDate:
    """A calendar date read from text. ``precision`` says how much of it the text gave."""

    value: date
    precision: Precision
    text: str
    start: int
    end: int

    def __post_init__(self) -> None:
        require_date(MODULE, "value", self.value)
        if self.precision not in PRECISIONS:
            raise ValueError(f"{MODULE}: precision: must be one of {sorted(PRECISIONS)}")
        require_span(MODULE, self.text, self.start, self.end)

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value.isoformat(),
            "precision": self.precision,
            "text": self.text,
            "start": self.start,
            "end": self.end,
        }


__all__ = ["ParsedDate", "Precision"]
