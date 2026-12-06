from dataclasses import dataclass
from typing import Any

from motif.agent.contracts._checks import require_span

MODULE = "contracts/period.py"


@dataclass(frozen=True)
class ParsedPeriod:
    """A length of time read from text, such as ``3개월`` or ``two years and ten days``."""

    years: int
    months: int
    days: int
    text: str
    start: int
    end: int

    def __post_init__(self) -> None:
        for field in ("years", "months", "days"):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{MODULE}: {field}: must be a non-negative integer")
        if not (self.years or self.months or self.days):
            raise ValueError(f"{MODULE}: period: must not be empty")
        require_span(MODULE, self.text, self.start, self.end)

    @property
    def iso(self) -> str:
        parts = (("Y", self.years), ("M", self.months), ("D", self.days))
        return "P" + "".join(f"{count}{unit}" for unit, count in parts if count)

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.iso, "text": self.text, "start": self.start, "end": self.end}


__all__ = ["ParsedPeriod"]
