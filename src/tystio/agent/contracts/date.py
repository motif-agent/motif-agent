from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from tystio.agent.contracts._checks import require_date, require_span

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


__all__ = ["ParsedDate", "Precision"]
