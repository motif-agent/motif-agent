import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Literal

from motif.agent.sdk import Context
from motif.packs.dart import _http, amount, corporation, response
from motif.packs.dart._pack import pack
from motif.packs.dart.transport import PROVIDER

MODULE = "packs/dart/statement.py"
MAX_QUOTED = 20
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
    year: str
    report: str
    division: str
    statement: str
    name: str
    order: int | None
    currency: str
    current_term: str
    current: Decimal | None
    current_cumulative: Decimal | None
    previous_term: str
    previous: Decimal | None
    previous_cumulative: Decimal | None
    earlier_term: str
    earlier: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "receipt_number": self.receipt_number,
            "year": self.year,
            "report": self.report,
            "division": self.division,
            "statement": self.statement,
            "name": self.name,
            "order": self.order,
            "currency": self.currency,
            "current_term": self.current_term,
            "current": _amount_text(self.current),
            "current_cumulative": _amount_text(self.current_cumulative),
            "previous_term": self.previous_term,
            "previous": _amount_text(self.previous),
            "previous_cumulative": _amount_text(self.previous_cumulative),
            "earlier_term": self.earlier_term,
            "earlier": _amount_text(self.earlier),
        }


def _amount_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _division(value: str | None) -> str | None:
    if value is not None and (not isinstance(value, str) or value not in DIVISIONS):
        raise ValueError(f"{MODULE}: division: {value!r} must be CFS or OFS")
    return value


def encode(corp_code: str, year: str | int, report: str) -> dict[str, str]:
    text = str(year) if isinstance(year, int) and not isinstance(year, bool) else year
    if not isinstance(text, str) or not YEAR.fullmatch(text) or int(text) < FIRST_YEAR:
        raise ValueError(f"{MODULE}: year: {year!r} must be a year from {FIRST_YEAR}, as YYYY")
    if not isinstance(report, str) or report not in REPORTS:
        raise ValueError(f"{MODULE}: report: {report!r} must be one of {sorted(REPORTS)}")
    return {"corp_code": corporation.validate(corp_code), "bsns_year": text, "reprt_code": report}


def _text(row: Mapping[str, Any], name: str) -> str:
    value = row.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{MODULE}: {name}: {value!r} is not text")
    return value.strip()


def _account(row: Mapping[str, Any]) -> Account:
    order = _text(row, "ord")
    if order and not ORDER.fullmatch(order):
        raise ValueError(
            f"{MODULE}: ord: {order[:MAX_QUOTED]!r} is not a whole number of 1 to 9 digits"
        )
    return Account(
        receipt_number=_text(row, "rcept_no"),
        year=_text(row, "bsns_year"),
        report=_text(row, "reprt_code"),
        division=_text(row, "fs_div"),
        statement=_text(row, "sj_div"),
        name=_text(row, "account_nm"),
        order=int(order) if order else None,
        currency=_text(row, "currency"),
        current_term=_text(row, "thstrm_nm"),
        current=amount.parse(_text(row, "thstrm_amount")),
        current_cumulative=amount.parse(_text(row, "thstrm_add_amount")),
        previous_term=_text(row, "frmtrm_nm"),
        previous=amount.parse(_text(row, "frmtrm_amount")),
        previous_cumulative=amount.parse(_text(row, "frmtrm_add_amount")),
        earlier_term=_text(row, "bfefrmtrm_nm"),
        earlier=amount.parse(_text(row, "bfefrmtrm_amount")),
    )


def parse(payload: Any, *, division: str | None = None) -> tuple[Account, ...]:
    """Read a ``fnlttSinglAcnt.json`` response; status ``013`` gives no accounts."""
    wanted = _division(division)
    accounts = (_account(row) for row in response.extract(payload))
    return tuple(found for found in accounts if wanted is None or found.division == wanted)


@pack.block(
    role="dart.statement.fetch", description="Key financial statement accounts of a report."
)
async def fetch(
    ctx: Context,
    corp_code: str,
    year: str | int,
    report: str,
    *,
    division: str | None = None,
    provider: str = PROVIDER,
) -> tuple[Account, ...]:
    """Block ``dart.statement.fetch``: report 11011 annual, 11012 half-year, 11013 Q1, 11014 Q3."""
    query = encode(corp_code, year, report)
    wanted = _division(division)
    return parse(await _http.get(ctx, provider, PATH, query), division=wanted)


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
