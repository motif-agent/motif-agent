"""Key financial statement accounts from OpenDART ``fnlttSinglAcnt.json``."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Literal, cast

from motif.agent.sdk import Context
from motif.packs.dart import _http, amount, corporation, response
from motif.packs.dart._pack import pack
from motif.packs.dart._shared.checks import is_count
from motif.packs.dart.transport import PROVIDER

MODULE = "packs/dart/statement.py"
PATH = "/api/fnlttSinglAcnt.json"
YEAR = re.compile(r"[0-9]{4}")
ORDER = re.compile(r"[0-9]{1,9}")
FIRST_YEAR = 2015
REPORTS = MappingProxyType(
    {
        "11011": "annual",
        "11012": "half-year",
        "11013": "first quarter",
        "11014": "third quarter",
    }
)
Division = Literal["CFS", "OFS"]
DIVISIONS = frozenset({"CFS", "OFS"})


@dataclass(frozen=True)
class Account:
    receipt_number: str
    year: str | None
    report: str | None
    division: str | None
    statement: str | None
    name: str | None
    order: int | None
    currency: str | None
    current_term: str | None
    current: Decimal | None
    current_cumulative: Decimal | None
    previous_term: str | None
    previous: Decimal | None
    previous_cumulative: Decimal | None
    earlier_term: str | None
    earlier: Decimal | None


def _division(value: object) -> Division | None:
    if value is None or (isinstance(value, str) and value in DIVISIONS):
        return cast("Division | None", value)
    raise ValueError(f"{MODULE}: division: {value!r} must be CFS or OFS")


def encode(corp_code: str, year: str | int, report: str) -> dict[str, str]:
    text = str(year) if is_count(year) else year
    if not isinstance(text, str) or not YEAR.fullmatch(text) or int(text) < FIRST_YEAR:
        raise ValueError(f"{MODULE}: year: {year!r} must be a year from {FIRST_YEAR}, as YYYY")
    if not isinstance(report, str) or report not in REPORTS:
        raise ValueError(f"{MODULE}: report: {report!r} must be one of {sorted(REPORTS)}")
    return {"corp_code": corporation.validate(corp_code), "bsns_year": text, "reprt_code": report}


def _order(row: Mapping[str, Any]) -> int | None:
    order = response.text(row, "ord")
    if order is None:
        return None
    if not ORDER.fullmatch(order):
        raise response.malformed("ord", order, "is not a whole number of 1 to 9 digits")
    return int(order)


def _amount(row: Mapping[str, Any], name: str) -> Decimal | None:
    text = response.text(row, name)
    try:
        return amount.parse(text)
    except ValueError:
        raise response.malformed(name, text, "is not an amount") from None


def _account(row: Mapping[str, Any]) -> Account:
    return Account(
        receipt_number=response.required(row, "rcept_no"),
        year=response.text(row, "bsns_year"),
        report=response.text(row, "reprt_code"),
        division=response.text(row, "fs_div"),
        statement=response.text(row, "sj_div"),
        name=response.text(row, "account_nm"),
        order=_order(row),
        currency=response.text(row, "currency"),
        current_term=response.text(row, "thstrm_nm"),
        current=_amount(row, "thstrm_amount"),
        current_cumulative=_amount(row, "thstrm_add_amount"),
        previous_term=response.text(row, "frmtrm_nm"),
        previous=_amount(row, "frmtrm_amount"),
        previous_cumulative=_amount(row, "frmtrm_add_amount"),
        earlier_term=response.text(row, "bfefrmtrm_nm"),
        earlier=_amount(row, "bfefrmtrm_amount"),
    )


def _accounts(payload: Any, wanted: Division | None) -> tuple[Account, ...]:
    accounts = (_account(row) for row in response.extract(payload))
    return tuple(found for found in accounts if wanted is None or found.division == wanted)


def parse(payload: Any, *, division: Division | None = None) -> tuple[Account, ...]:
    """Read ``fnlttSinglAcnt.json``; status ``013`` gives none; bad fields raise ResponseError."""
    return _accounts(payload, _division(division))


@pack.block(
    role="dart.statement.fetch", description="Key financial statement accounts of a report."
)
async def fetch(
    ctx: Context,
    corp_code: str,
    year: str | int,
    report: str,
    *,
    division: Division | None = None,
    provider: str = PROVIDER,
) -> tuple[Account, ...]:
    """Block ``dart.statement.fetch``: report 11011 annual, 11012 half-year, 11013 Q1, 11014 Q3."""
    query = encode(corp_code, year, report)
    wanted = _division(division)
    return _accounts(await _http.get(ctx, provider, PATH, query), wanted)


__all__ = [
    "DIVISIONS",
    "FIRST_YEAR",
    "PATH",
    "REPORTS",
    "Account",
    "Division",
    "encode",
    "fetch",
    "parse",
]
