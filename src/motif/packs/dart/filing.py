"""Filings (공시) listed by OpenDART's ``/api/list.json``.

``fetch(ctx, corp_code, start, end, kind)`` is the block ``dart.filing.fetch``: it sends the
request through the app's ``dart`` provider, so the run audits it. ``encode`` builds and checks
the query; ``parse`` reads the response into a ``FilingPage`` of ``Filing`` records; both are
pure. The API key is not part of the query: the provider's transport adds it.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from motif.agent.sdk import Context
from motif.packs.dart import _http, corporation, response
from motif.packs.dart._pack import pack
from motif.packs.dart.transport import PROVIDER

MODULE = "packs/dart/filing.py"
PATH = "/api/list.json"
VIEWER = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="
DAY = re.compile(r"^\d{8}$")
# Filing types (pblntf_ty): A periodic, B major events, C issuance, D shareholding, E other,
# F external audit, G funds, H asset-backed securities, I exchange, J Fair Trade Commission.
KINDS = frozenset("ABCDEFGHIJ")
MAX_COUNT = 100


@dataclass(frozen=True)
class Filing:
    """One filing: who filed what and when, with its receipt number (접수번호)."""

    corp_code: str
    corp_name: str
    corp_class: str
    stock_code: str | None
    report_name: str
    receipt_number: str
    filer: str
    receipt_date: date
    remark: str

    @property
    def url(self) -> str:
        """The filing's page on the DART viewer."""
        return VIEWER + self.receipt_number

    def to_dict(self) -> dict[str, Any]:
        return {
            "corp_code": self.corp_code,
            "corp_name": self.corp_name,
            "corp_class": self.corp_class,
            "stock_code": self.stock_code,
            "report_name": self.report_name,
            "receipt_number": self.receipt_number,
            "filer": self.filer,
            "receipt_date": self.receipt_date.isoformat(),
            "remark": self.remark,
            "url": self.url,
        }


@dataclass(frozen=True)
class FilingPage:
    """One page of filings, with the totals OpenDART reports for the whole search."""

    filings: tuple[Filing, ...]
    page: int
    total_pages: int
    total_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "filings": [filing.to_dict() for filing in self.filings],
            "page": self.page,
            "total_pages": self.total_pages,
            "total_count": self.total_count,
        }


def _day(value: str | date, field: str = "date") -> date:
    """Read a ``YYYYMMDD`` date (or take a ``date``); raise ``ValueError`` if it is not one."""
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not DAY.fullmatch(value):
        raise ValueError(f"{MODULE}: {field}: {value!r} must be YYYYMMDD")
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError:
        raise ValueError(f"{MODULE}: {field}: {value!r} is not a calendar date") from None


def encode(
    corp_code: str,
    start: str | date,
    end: str | date,
    kind: str | None = None,
    *,
    page: int = 1,
    count: int = MAX_COUNT,
) -> dict[str, str]:
    """The ``list.json`` query for ``corp_code``'s filings from ``start`` to ``end``."""
    first, last = _day(start, "start"), _day(end, "end")
    if first > last:
        raise ValueError(f"{MODULE}: start: {first:%Y%m%d} is after end {last:%Y%m%d}")
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError(f"{MODULE}: page: {page!r} must be a whole number from 1")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COUNT:
        raise ValueError(f"{MODULE}: count: {count!r} must be from 1 to {MAX_COUNT}")
    query = {
        "corp_code": corporation.validate(corp_code),
        "bgn_de": f"{first:%Y%m%d}",
        "end_de": f"{last:%Y%m%d}",
        "page_no": str(page),
        "page_count": str(count),
    }
    if kind is not None:
        if kind not in KINDS:
            raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {''.join(sorted(KINDS))}")
        query["pblntf_ty"] = kind
    return query


def _text(row: Mapping[str, Any], name: str) -> str:
    value = row.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{MODULE}: {name}: {value!r} is not text")
    return value.strip()


def _whole(payload: Mapping[str, Any], name: str, default: int) -> int:
    value = payload.get(name, default)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ValueError(f"{MODULE}: {name}: {value!r} is not a whole number")


def _filing(row: Mapping[str, Any]) -> Filing:
    return Filing(
        corp_code=_text(row, "corp_code"),
        corp_name=_text(row, "corp_name"),
        corp_class=_text(row, "corp_cls"),
        stock_code=_text(row, "stock_code") or None,
        report_name=_text(row, "report_nm"),
        receipt_number=_text(row, "rcept_no"),
        filer=_text(row, "flr_nm"),
        receipt_date=_day(_text(row, "rcept_dt"), "rcept_dt"),
        remark=_text(row, "rm"),
    )


def parse(payload: Any) -> FilingPage:
    """Read a ``list.json`` response; status ``013`` gives an empty page."""
    rows = response.extract(payload)
    filings = tuple(_filing(row) for row in rows)
    if not filings:
        return FilingPage((), 1, 0, 0)
    return FilingPage(
        filings,
        _whole(payload, "page_no", 1),
        _whole(payload, "total_page", 1),
        _whole(payload, "total_count", len(filings)),
    )


@pack.block(role="dart.filing.fetch", description="List a company's filings in a date range.")
async def fetch(
    ctx: Context,
    corp_code: str,
    start: str | date,
    end: str | date,
    kind: str | None = None,
    *,
    page: int = 1,
    count: int = MAX_COUNT,
    provider: str = PROVIDER,
) -> FilingPage:
    """List a company's filings from ``start`` to ``end`` (YYYYMMDD), optionally of one kind."""
    query = encode(corp_code, start, end, kind, page=page, count=count)
    return parse(await _http.get(ctx, provider, PATH, query))


__all__ = ["KINDS", "MAX_COUNT", "PATH", "Filing", "FilingPage", "encode", "fetch", "parse"]
