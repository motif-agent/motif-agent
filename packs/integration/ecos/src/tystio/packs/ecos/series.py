"""Time series from ECOS ``StatisticSearch``: the query, the page read and the block."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Literal

from tystio.agent.sdk import Context
from tystio.packs.ecos import _http, response
from tystio.packs.ecos._http import DEFAULT_COUNT, Language
from tystio.packs.ecos._pack import pack
from tystio.packs.ecos.transport import PROVIDER

MODULE = "packs/ecos/series.py"
SERVICE = "StatisticSearch"
MAX_ITEMS = 4
MONTH = r"(?:0[1-9]|1[0-2])"
Cycle = Literal["A", "S", "Q", "M", "SM", "D"]
PERIODS = MappingProxyType(
    {
        "A": re.compile(r"[0-9]{4}"),
        "S": re.compile(r"[0-9]{4}S[12]"),
        "Q": re.compile(r"[0-9]{4}Q[1-4]"),
        "M": re.compile(rf"[0-9]{{4}}{MONTH}"),
        "SM": re.compile(rf"[0-9]{{4}}{MONTH}S[12]"),
        "D": re.compile(rf"[0-9]{{4}}{MONTH}[0-3][0-9]"),
    }
)
FORMATS = MappingProxyType(
    {"A": "YYYY", "S": "YYYYS1", "Q": "YYYYQ1", "M": "YYYYMM", "SM": "YYYYMMS1", "D": "YYYYMMDD"}
)


@dataclass(frozen=True)
class Label:
    code: str
    name: str | None


@dataclass(frozen=True)
class Observation:
    code: str
    name: str | None
    items: tuple[Label, ...]
    unit: str | None
    weight: Decimal | None
    time: str
    value: Decimal | None


@dataclass(frozen=True)
class SeriesPage:
    observations: tuple[Observation, ...]
    total_count: int


def _period(cycle: str, value: object, field: str) -> str:
    if not isinstance(value, str) or not PERIODS[cycle].fullmatch(value):
        raise ValueError(f"{MODULE}: {field}: {value!r} must be {FORMATS[cycle]} for cycle {cycle}")
    if cycle == "D":
        try:
            datetime.strptime(value, "%Y%m%d")
        except ValueError:
            raise ValueError(f"{MODULE}: {field}: {value!r} is not a calendar date") from None
    return value


def _items(items: Sequence[str]) -> tuple[str, ...]:
    if isinstance(items, str) or not isinstance(items, Sequence) or len(items) > MAX_ITEMS:
        raise ValueError(f"{MODULE}: items: give at most {MAX_ITEMS} item codes as a sequence")
    return tuple(_http.segment(MODULE, "items", item) for item in items)


def encode(  # noqa: PLR0913 -- mirrors the ECOS StatisticSearch path segments
    code: str,
    cycle: Cycle,
    *,
    start: str,
    end: str,
    items: Sequence[str] = (),
    language: Language = "kr",
    first: int = 1,
    count: int = DEFAULT_COUNT,
) -> str:
    """The request path without the key; items are item codes 1 to 4 in order."""
    if not isinstance(cycle, str) or cycle not in PERIODS:
        raise ValueError(f"{MODULE}: cycle: {cycle!r} must be one of {sorted(PERIODS)}")
    begin, finish = _period(cycle, start, "start"), _period(cycle, end, "end")
    if begin > finish:
        raise ValueError(f"{MODULE}: start: {begin} is after end {finish}")
    segments = (_http.segment(MODULE, "code", code), cycle, begin, finish, *_items(items))
    return _http.address(MODULE, SERVICE, segments, language=language, first=first, count=count)


def _labels(row: Mapping[str, Any]) -> tuple[Label, ...]:
    found = []
    for index in range(1, MAX_ITEMS + 1):
        code = response.text(row, f"ITEM_CODE{index}")
        if code is not None:
            found.append(Label(code, response.text(row, f"ITEM_NAME{index}")))
    return tuple(found)


def _observation(row: Mapping[str, Any]) -> Observation:
    return Observation(
        code=response.required(row, "STAT_CODE"),
        name=response.text(row, "STAT_NAME"),
        items=_labels(row),
        unit=response.text(row, "UNIT_NAME"),
        weight=response.number(row, "WGT"),
        time=response.required(row, "TIME"),
        value=response.number(row, "DATA_VALUE"),
    )


def parse(payload: Any) -> SeriesPage:
    """Read ``StatisticSearch``; ``INFO-200`` gives an empty page; a blank value is ``None``."""
    rows, total = response.extract(payload, SERVICE)
    return SeriesPage(tuple(_observation(row) for row in rows), total)


@pack.block(role="ecos.series.fetch", description="Read one page of an ECOS time series.")
async def fetch(  # noqa: PLR0913 -- mirrors the ECOS StatisticSearch path segments
    ctx: Context,
    code: str,
    cycle: Cycle,
    *,
    start: str,
    end: str,
    items: Sequence[str] = (),
    language: Language = "kr",
    first: int = 1,
    count: int = DEFAULT_COUNT,
    provider: str = PROVIDER,
) -> SeriesPage:
    """Block ``ecos.series.fetch``: rows ``first`` to ``first + count - 1`` of the series."""
    path = encode(
        code, cycle, start=start, end=end, items=items, language=language, first=first, count=count
    )
    return parse(await _http.get(ctx, provider, path))


__all__ = [
    "PERIODS",
    "SERVICE",
    "Cycle",
    "Label",
    "Observation",
    "SeriesPage",
    "encode",
    "fetch",
    "parse",
]
