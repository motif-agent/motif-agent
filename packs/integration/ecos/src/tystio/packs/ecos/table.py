"""ECOS statistical tables from ``StatisticTableList``: codes to use with ``series.fetch``."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from tystio.agent.sdk import Context
from tystio.packs.ecos import _http, response
from tystio.packs.ecos._http import DEFAULT_COUNT, Language
from tystio.packs.ecos._pack import pack
from tystio.packs.ecos.transport import PROVIDER

MODULE = "packs/ecos/table.py"
SERVICE = "StatisticTableList"
FLAGS = MappingProxyType({"Y": True, "N": False})


@dataclass(frozen=True)
class Table:
    code: str
    name: str | None
    parent: str | None
    cycle: str | None
    searchable: bool | None
    organization: str | None


@dataclass(frozen=True)
class TablePage:
    tables: tuple[Table, ...]
    total_count: int


def encode(
    *,
    code: str | None = None,
    language: Language = "kr",
    first: int = 1,
    count: int = DEFAULT_COUNT,
) -> str:
    """Every table, or with ``code`` that table and the tables under it."""
    segments = () if code is None else (_http.segment(MODULE, "code", code),)
    return _http.address(MODULE, SERVICE, segments, language=language, first=first, count=count)


def _searchable(row: Mapping[str, Any]) -> bool | None:
    flag = response.text(row, "SRCH_YN")
    if flag is None:
        return None
    if flag not in FLAGS:
        raise response.malformed("SRCH_YN", flag, "is not Y or N")
    return FLAGS[flag]


def _table(row: Mapping[str, Any]) -> Table:
    return Table(
        code=response.required(row, "STAT_CODE"),
        name=response.text(row, "STAT_NAME"),
        parent=response.text(row, "P_STAT_CODE"),
        cycle=response.text(row, "CYCLE"),
        searchable=_searchable(row),
        organization=response.text(row, "ORG_NAME"),
    )


def parse(payload: Any) -> TablePage:
    """Read ``StatisticTableList``; ``searchable`` is whether ``series.fetch`` can read it."""
    rows, total = response.extract(payload, SERVICE)
    return TablePage(tuple(_table(row) for row in rows), total)


@pack.block(role="ecos.table.fetch", description="List ECOS statistical tables.")
async def fetch(
    ctx: Context,
    *,
    code: str | None = None,
    language: Language = "kr",
    first: int = 1,
    count: int = DEFAULT_COUNT,
    provider: str = PROVIDER,
) -> TablePage:
    """Block ``ecos.table.fetch``: rows ``first`` to ``first + count - 1``."""
    path = encode(code=code, language=language, first=first, count=count)
    return parse(await _http.get(ctx, provider, path))


__all__ = ["SERVICE", "Table", "TablePage", "encode", "fetch", "parse"]
