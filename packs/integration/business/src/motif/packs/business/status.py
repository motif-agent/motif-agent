"""Registration status from the National Tax Service ``status`` call: the query, rows and block."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any

from motif.agent.packkit import Context
from motif.packs.business import _http, number, response
from motif.packs.business._pack import pack
from motif.packs.business.transport import PROVIDER

MODULE = "packs/business/status.py"
PATH = "/api/nts-businessman/v1/status"
MAX_NUMBERS = 100


class State(StrEnum):
    ACTIVE = "01"
    SUSPENDED = "02"
    CLOSED = "03"


STATES = frozenset(State)


@dataclass(frozen=True)
class Status:
    number: str
    registered: bool
    state: State | None
    state_name: str | None
    tax_type: str | None
    tax_type_name: str | None
    closed: date | None
    tax_type_changed: date | None
    invoice_applied: date | None


def numbers(module: str, values: Sequence[str]) -> list[str]:
    """Each number checked and as ten digits; 1 to 100 numbers."""
    if isinstance(values, str) or not isinstance(values, Sequence):
        raise ValueError(f"{module}: numbers: give the numbers as a sequence")
    if not 1 <= len(values) <= MAX_NUMBERS:
        raise ValueError(f"{module}: numbers: give 1 to {MAX_NUMBERS} numbers")
    return [number.normalize(value) for value in values]


def encode(values: Sequence[str]) -> dict[str, list[str]]:
    """The JSON body; hyphens are dropped and a wrong check digit is refused before any call."""
    return {"b_no": numbers(MODULE, values)}


def read(row: Mapping[str, Any]) -> Status:
    """One status row; a blank state code means the number is not registered."""
    code = response.text(row, "b_stt_cd")
    if code is not None and code not in STATES:
        raise response.malformed("b_stt_cd", code, "is not 01, 02 or 03")
    state = None if code is None else State(code)
    return Status(
        number=response.required(row, "b_no"),
        registered=state is not None,
        state=state,
        state_name=response.text(row, "b_stt"),
        tax_type=None if state is None else response.text(row, "tax_type_cd"),
        tax_type_name=None if state is None else response.text(row, "tax_type"),
        closed=response.day(row, "end_dt"),
        tax_type_changed=response.day(row, "tax_type_change_dt"),
        invoice_applied=response.day(row, "invoice_apply_dt"),
    )


def parse(payload: Any) -> tuple[Status, ...]:
    """Read the ``data`` rows; a status other than ``OK`` raises ResponseError."""
    return tuple(read(row) for row in response.extract(payload))


@pack.block(role="business.status.fetch", description="Look up business registration status.")
async def fetch(
    ctx: Context, values: Sequence[str], *, provider: str = PROVIDER
) -> tuple[Status, ...]:
    """Block ``business.status.fetch``: 1 to 100 numbers, each checked before the call."""
    return parse(await _http.post(ctx, provider, PATH, encode(values)))


__all__ = ["MAX_NUMBERS", "PATH", "STATES", "State", "Status", "encode", "fetch", "parse"]
