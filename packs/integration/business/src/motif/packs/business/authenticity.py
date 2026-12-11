"""Authenticity from the National Tax Service ``validate`` call: do the details match the record."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from types import MappingProxyType
from typing import Any

from motif.agent.packkit import Context
from motif.packs.business import _http, number, response, status
from motif.packs.business._pack import pack
from motif.packs.business.transport import PROVIDER

MODULE = "packs/business/authenticity.py"
PATH = "/api/nts-businessman/v1/validate"
MAX_NAME = 100
DAY = re.compile(r"[0-9]{8}")
CORPORATE = re.compile(r"[0-9]{13}")
VERDICTS = MappingProxyType({"01": True, "02": False})


@dataclass(frozen=True)
class Registration:
    number: str
    start: str | date
    representative: str
    name: str | None = None
    corporate_number: str | None = None


@dataclass(frozen=True)
class Authenticity:
    number: str
    valid: bool
    message: str | None
    status: status.Status | None


def _start(value: object) -> str:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return f"{value:%Y%m%d}"
    if not isinstance(value, str) or not DAY.fullmatch(value):
        raise ValueError(f"{MODULE}: start: {value!r} must be a date or YYYYMMDD")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError:
        raise ValueError(f"{MODULE}: start: {value!r} is not a calendar date") from None
    return value


def _name(value: object, field: str, *, optional: bool) -> str:
    if value is None and optional:
        return ""
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_NAME:
        raise ValueError(f"{MODULE}: {field}: give 1 to {MAX_NAME} characters")
    return value.strip()


def _corporate(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or not CORPORATE.fullmatch(value.replace("-", "")):
        raise ValueError(f"{MODULE}: corporate_number: must be 13 digits")
    return value.replace("-", "")


def _business(registration: object) -> dict[str, str]:
    if not isinstance(registration, Registration):
        raise ValueError(f"{MODULE}: registrations: each must be a Registration")
    return {
        "b_no": number.normalize(registration.number),
        "start_dt": _start(registration.start),
        "p_nm": _name(registration.representative, "representative", optional=False),
        "p_nm2": "",
        "b_nm": _name(registration.name, "name", optional=True),
        "corp_no": _corporate(registration.corporate_number),
        "b_sector": "",
        "b_type": "",
        "b_adr": "",
    }


def encode(registrations: Sequence[Registration]) -> dict[str, list[dict[str, str]]]:
    """The JSON body; each number's check digit is checked before any call."""
    if not isinstance(registrations, list | tuple):
        raise ValueError(f"{MODULE}: registrations: give the registrations as a sequence")
    if not 1 <= len(registrations) <= status.MAX_NUMBERS:
        raise ValueError(f"{MODULE}: registrations: give 1 to {status.MAX_NUMBERS}")
    return {"businesses": [_business(registration) for registration in registrations]}


def _status(row: Mapping[str, Any]) -> status.Status | None:
    found = row.get("status")
    if found is None:
        return None
    if not isinstance(found, Mapping):
        raise response.malformed("status", found, "is not an object")
    return status.read(found)


def _authenticity(row: Mapping[str, Any]) -> Authenticity:
    verdict = response.required(row, "valid")
    if verdict not in VERDICTS:
        raise response.malformed("valid", verdict, "is not 01 or 02")
    valid = VERDICTS[verdict]
    return Authenticity(
        number=response.required(row, "b_no"),
        valid=valid,
        message=response.text(row, "valid_msg"),
        status=_status(row) if valid else None,
    )


def parse(payload: Any) -> tuple[Authenticity, ...]:
    """Read the ``data`` rows; ``valid`` is whether every given detail matches the record."""
    return tuple(_authenticity(row) for row in response.extract(payload))


@pack.block(
    role="business.authenticity.fetch",
    description="Check business registration details against the tax record.",
)
async def fetch(
    ctx: Context, registrations: Sequence[Registration], *, provider: str = PROVIDER
) -> tuple[Authenticity, ...]:
    """Block ``business.authenticity.fetch``: 1 to 100 registrations, checked before the call."""
    return parse(await _http.post(ctx, provider, PATH, encode(registrations)))


__all__ = ["PATH", "VERDICTS", "Authenticity", "Registration", "encode", "fetch", "parse"]
