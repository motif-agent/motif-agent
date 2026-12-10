"""Disclosure filings from OpenDART ``list.json``: the query, the page read and the block."""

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
DAY = re.compile(r"[0-9]{8}")
WHOLE = re.compile(r"[0-9]{1,9}")
MAX_WHOLE = 10**9
KINDS = frozenset("ABCDEFGHIJ")
MAX_COUNT = 100


@dataclass(frozen=True)
class Filing:
    corp_code: str
    corp_name: str | None
    corp_class: str | None
    stock_code: str | None
    report_name: str | None
    receipt_number: str
    filer: str | None
    receipt_date: date | None
    remark: str | None

    @property
    def url(self) -> str:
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
            "receipt_date": None if self.receipt_date is None else self.receipt_date.isoformat(),
            "remark": self.remark,
            "url": self.url,
        }


@dataclass(frozen=True)
class FilingPage:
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


def _day(value: str | date, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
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
    *,
    kind: str | None = None,
    page: int = 1,
    count: int = MAX_COUNT,
) -> dict[str, str]:
    first, last = _day(start, "start"), _day(end, "end")
    if first > last:
        raise ValueError(f"{MODULE}: start: {first:%Y%m%d} is after end {last:%Y%m%d}")
    if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page < MAX_WHOLE:
        raise ValueError(f"{MODULE}: page: must be a whole number from 1 to {MAX_WHOLE - 1}")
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
        if not isinstance(kind, str) or kind not in KINDS:
            raise ValueError(f"{MODULE}: kind: {kind!r} must be one of {''.join(sorted(KINDS))}")
        query["pblntf_ty"] = kind
    return query


def _whole(payload: Mapping[str, Any], name: str, default: int) -> int:
    value = payload.get(name, default)
    if isinstance(value, str) and WHOLE.fullmatch(value):
        return int(value)
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < MAX_WHOLE:
        return value
    raise response.malformed(name, value, f"is not a whole number below {MAX_WHOLE}")


def _received(row: Mapping[str, Any]) -> date | None:
    text = response.text(row, "rcept_dt")
    if text is None:
        return None
    try:
        return _day(text, "rcept_dt")
    except ValueError:
        raise response.malformed("rcept_dt", text, "is not a YYYYMMDD date") from None


def _filing(row: Mapping[str, Any]) -> Filing:
    return Filing(
        corp_code=response.required(row, "corp_code"),
        corp_name=response.text(row, "corp_name"),
        corp_class=response.text(row, "corp_cls"),
        stock_code=response.text(row, "stock_code"),
        report_name=response.text(row, "report_nm"),
        receipt_number=response.required(row, "rcept_no"),
        filer=response.text(row, "flr_nm"),
        receipt_date=_received(row),
        remark=response.text(row, "rm"),
    )


def parse(payload: Any) -> FilingPage:
    """Read ``list.json``; ``013`` gives an empty page; bad fields raise ResponseError."""
    filings = tuple(_filing(row) for row in response.extract(payload))
    return FilingPage(
        filings,
        _whole(payload, "page_no", 1),
        _whole(payload, "total_page", 1 if filings else 0),
        _whole(payload, "total_count", len(filings)),
    )


@pack.block(role="dart.filing.fetch", description="List a company's filings in a date range.")
async def fetch(  # noqa: PLR0913 -- mirrors the OpenDART list query parameters
    ctx: Context,
    corp_code: str,
    start: str | date,
    end: str | date,
    *,
    kind: str | None = None,
    page: int = 1,
    count: int = MAX_COUNT,
    provider: str = PROVIDER,
) -> FilingPage:
    """Block ``dart.filing.fetch``: one page of filings, through the app's ``dart`` provider."""
    query = encode(corp_code, start, end, kind=kind, page=page, count=count)
    return parse(await _http.get(ctx, provider, PATH, query))


__all__ = ["KINDS", "MAX_COUNT", "PATH", "Filing", "FilingPage", "encode", "fetch", "parse"]
