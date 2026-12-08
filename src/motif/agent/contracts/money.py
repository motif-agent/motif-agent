import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from motif.agent.contracts._checks import require_decimal

MODULE = "contracts/money.py"
CURRENCY = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class Money:
    """An amount in one currency. ``currency`` is an ISO 4217 code such as ``KRW``."""

    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        require_decimal(MODULE, "amount", self.amount)
        if not isinstance(self.currency, str) or not CURRENCY.fullmatch(self.currency):
            raise ValueError(f"{MODULE}: currency: must be a three-letter ISO 4217 code")

    def to_dict(self) -> dict[str, Any]:
        return {"amount": str(self.amount), "currency": self.currency}


__all__ = ["Money"]
