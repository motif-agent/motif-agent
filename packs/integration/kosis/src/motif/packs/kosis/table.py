"""KOSIS table search from ``statisticsSearch.do``: the ids to use with ``data.fetch``."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from motif.agent.sdk import Context
from motif.packs.kosis import _http, response
from motif.packs.kosis._pack import pack
from motif.packs.kosis._shared.checks import is_count
from motif.packs.kosis.transport import PROVIDER

MODULE = "packs/kosis/table.py"
PATH = "/openapi/statisticsSearch.do"
MAX_SEARCH = 100
MAX_WHOLE = 10**9
MAX_COUNT = 100
DEFAULT_COUNT = 20
Order = Literal["RANK", "DATE"]
ORDERS = frozenset({"RANK", "DATE"})


@dataclass(frozen=True)
class Table:
    organization: str
    organization_name: str | None
    table: str
    name: str | None
    survey: str | None
    start: str | None
    end: str | None


def encode(
    text: str,
    *,
    organization: str | None = None,
    order: Order = "RANK",
    first: int = 1,
    count: int = DEFAULT_COUNT,
) -> dict[str, str]:
    """The query without the key; ``order`` RANK is by relevance, DATE by newest."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_SEARCH:
        raise ValueError(f"{MODULE}: text: give 1 to {MAX_SEARCH} characters to search for")
    if not isinstance(order, str) or order not in ORDERS:
        raise ValueError(f"{MODULE}: order: {order!r} must be RANK or DATE")
    if not is_count(first) or not 1 <= first < MAX_WHOLE:
        raise ValueError(f"{MODULE}: first: must be a whole number from 1 to {MAX_WHOLE - 1}")
    if not is_count(count) or not 1 <= count <= MAX_COUNT:
        raise ValueError(f"{MODULE}: count: {count!r} must be from 1 to {MAX_COUNT}")
    query = {
        **dict(_http.COMMON),
        "searchNm": text.strip(),
        "sort": order,
        "startCount": str(first),
        "resultCount": str(count),
    }
    if organization is not None:
        query["orgId"] = _http.code(MODULE, "organization", organization)
    return query


def _table(row: Mapping[str, Any]) -> Table:
    return Table(
        organization=response.required(row, "ORG_ID"),
        organization_name=response.text(row, "ORG_NM"),
        table=response.required(row, "TBL_ID"),
        name=response.text(row, "TBL_NM"),
        survey=response.text(row, "STAT_NM"),
        start=response.text(row, "STRT_PRD_DE"),
        end=response.text(row, "END_PRD_DE"),
    )


def parse(payload: Any) -> tuple[Table, ...]:
    """Read the search rows; error ``30`` (nothing found) gives an empty tuple."""
    return tuple(_table(row) for row in response.extract(payload))


@pack.block(role="kosis.table.fetch", description="Search KOSIS statistical tables by words.")
async def fetch(  # noqa: PLR0913 -- mirrors the KOSIS statisticsSearch parameters
    ctx: Context,
    text: str,
    *,
    organization: str | None = None,
    order: Order = "RANK",
    first: int = 1,
    count: int = DEFAULT_COUNT,
    provider: str = PROVIDER,
) -> tuple[Table, ...]:
    """Block ``kosis.table.fetch``: tables whose names or contents match ``text``."""
    query = encode(text, organization=organization, order=order, first=first, count=count)
    return parse(await _http.get(ctx, provider, PATH, query))


__all__ = ["ORDERS", "PATH", "Order", "Table", "encode", "fetch", "parse"]
