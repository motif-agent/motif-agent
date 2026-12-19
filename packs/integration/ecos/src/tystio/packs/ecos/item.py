"""The items of an ECOS table from ``StatisticItemList``: item codes for ``series.fetch``."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from tystio.agent.sdk import Context
from tystio.packs.ecos import _http, response
from tystio.packs.ecos._http import DEFAULT_COUNT, Language
from tystio.packs.ecos._pack import pack
from tystio.packs.ecos.transport import PROVIDER

MODULE = "packs/ecos/item.py"
SERVICE = "StatisticItemList"


@dataclass(frozen=True)
class Item:
    table: str
    code: str
    name: str | None
    group: str | None
    group_name: str | None
    parent: str | None
    cycle: str | None
    start: str | None
    end: str | None
    unit: str | None


@dataclass(frozen=True)
class ItemPage:
    items: tuple[Item, ...]
    total_count: int


def encode(
    code: str, *, language: Language = "kr", first: int = 1, count: int = DEFAULT_COUNT
) -> str:
    segments = (_http.segment(MODULE, "code", code),)
    return _http.address(MODULE, SERVICE, segments, language=language, first=first, count=count)


def _item(row: Mapping[str, Any]) -> Item:
    return Item(
        table=response.required(row, "STAT_CODE"),
        code=response.required(row, "ITEM_CODE"),
        name=response.text(row, "ITEM_NAME"),
        group=response.text(row, "GRP_CODE"),
        group_name=response.text(row, "GRP_NAME"),
        parent=response.text(row, "P_ITEM_CODE"),
        cycle=response.text(row, "CYCLE"),
        start=response.text(row, "START_TIME"),
        end=response.text(row, "END_TIME"),
        unit=response.text(row, "UNIT_NAME"),
    )


def parse(payload: Any) -> ItemPage:
    """Read ``StatisticItemList``; an item is listed once for each cycle it is published in."""
    rows, total = response.extract(payload, SERVICE)
    return ItemPage(tuple(_item(row) for row in rows), total)


@pack.block(role="ecos.item.fetch", description="List the items of an ECOS table.")
async def fetch(
    ctx: Context,
    code: str,
    *,
    language: Language = "kr",
    first: int = 1,
    count: int = DEFAULT_COUNT,
    provider: str = PROVIDER,
) -> ItemPage:
    """Block ``ecos.item.fetch``: rows ``first`` to ``first + count - 1`` of table ``code``."""
    path = encode(code, language=language, first=first, count=count)
    return parse(await _http.get(ctx, provider, path))


__all__ = ["SERVICE", "Item", "ItemPage", "encode", "fetch", "parse"]
