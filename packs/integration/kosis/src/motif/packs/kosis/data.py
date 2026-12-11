"""Statistical data from KOSIS ``statisticsParameterData.do``: the query, the rows and the block."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from motif.agent.sdk import Context
from motif.packs.kosis import _http, response
from motif.packs.kosis._pack import pack
from motif.packs.kosis._shared.checks import is_count
from motif.packs.kosis.transport import PROVIDER

MODULE = "packs/kosis/data.py"
PATH = "/openapi/Param/statisticsParameterData.do"
MAX_LEVELS = 8
MAX_LATEST = 100
ORGANIZATION = re.compile(r"[0-9]{1,10}")
PERIOD = re.compile(r"[0-9]{4}(?:[0-9]{2}){0,2}")
NUMBER = re.compile(r"-?[0-9]{1,30}(?:\.[0-9]{1,30})?")
Cycle = Literal["Y", "H", "Q", "M", "D"]
CYCLES = frozenset({"Y", "H", "Q", "M", "D"})


@dataclass(frozen=True)
class Classification:
    code: str
    name: str | None
    dimension: str | None


@dataclass(frozen=True)
class Datum:
    organization: str
    table: str
    table_name: str | None
    item: str
    item_name: str | None
    classifications: tuple[Classification, ...]
    unit: str | None
    cycle: str | None
    period: str
    text: str | None
    value: Decimal | None


def _organization(value: object) -> str:
    if not isinstance(value, str) or not ORGANIZATION.fullmatch(value):
        raise ValueError(f"{MODULE}: organization: {value!r} must be 1 to 10 digits")
    return value


def _period(value: object, field: str) -> str:
    if not isinstance(value, str) or not PERIOD.fullmatch(value):
        raise ValueError(f"{MODULE}: {field}: {value!r} must be YYYY, YYYYNN or YYYYNNNN")
    return value


def _periods(start: str | None, end: str | None, latest: int | None) -> dict[str, str]:
    if latest is not None:
        if start is not None or end is not None:
            raise ValueError(f"{MODULE}: latest: give either latest or start and end")
        if not is_count(latest) or not 1 <= latest <= MAX_LATEST:
            raise ValueError(f"{MODULE}: latest: {latest!r} must be from 1 to {MAX_LATEST}")
        return {"newEstPrdCnt": str(latest)}
    first, last = _period(start, "start"), _period(end, "end")
    if len(first) != len(last) or first > last:
        raise ValueError(f"{MODULE}: start: {first} does not come before end {last}")
    return {"startPrdDe": first, "endPrdDe": last}


def _levels(levels: Sequence[Sequence[str]]) -> dict[str, str]:
    if isinstance(levels, str) or not isinstance(levels, Sequence):
        raise ValueError(f"{MODULE}: levels: give a sequence of code sequences, such as [['ALL']]")
    if not 1 <= len(levels) <= MAX_LEVELS:
        raise ValueError(f"{MODULE}: levels: give 1 to {MAX_LEVELS} classification levels")
    return {
        f"objL{index}": _http.codes(MODULE, f"levels[{index - 1}]", codes)
        for index, codes in enumerate(levels, start=1)
    }


def encode(  # noqa: PLR0913 -- mirrors the KOSIS statisticsParameterData parameters
    organization: str,
    table: str,
    cycle: Cycle,
    *,
    items: Sequence[str],
    levels: Sequence[Sequence[str]],
    start: str | None = None,
    end: str | None = None,
    latest: int | None = None,
) -> dict[str, str]:
    """The query without the key; ``latest`` asks for the newest periods instead of a range."""
    if not isinstance(cycle, str) or cycle not in CYCLES:
        raise ValueError(f"{MODULE}: cycle: {cycle!r} must be one of {sorted(CYCLES)}")
    return {
        **dict(_http.COMMON),
        "orgId": _organization(organization),
        "tblId": _http.code(MODULE, "table", table),
        "itmId": _http.codes(MODULE, "items", items),
        **_levels(levels),
        "prdSe": cycle,
        **_periods(start, end, latest),
    }


def _classifications(row: Mapping[str, Any]) -> tuple[Classification, ...]:
    found = []
    for index in range(1, MAX_LEVELS + 1):
        code = response.text(row, f"C{index}")
        if code is not None:
            name = response.text(row, f"C{index}_NM")
            found.append(Classification(code, name, response.text(row, f"C{index}_OBJ_NM")))
    return tuple(found)


def _datum(row: Mapping[str, Any]) -> Datum:
    text = response.text(row, "DT")
    return Datum(
        organization=response.required(row, "ORG_ID"),
        table=response.required(row, "TBL_ID"),
        table_name=response.text(row, "TBL_NM"),
        item=response.required(row, "ITM_ID"),
        item_name=response.text(row, "ITM_NM"),
        classifications=_classifications(row),
        unit=response.text(row, "UNIT_NM"),
        cycle=response.text(row, "PRD_SE"),
        period=response.required(row, "PRD_DE"),
        text=text,
        value=None if text is None or not NUMBER.fullmatch(text) else Decimal(text),
    )


def parse(payload: Any) -> tuple[Datum, ...]:
    """Read the rows; ``value`` is ``None`` unless ``text`` is a plain decimal such as ``-1.5``."""
    return tuple(_datum(row) for row in response.extract(payload))


@pack.block(role="kosis.data.fetch", description="Read the data of a KOSIS statistical table.")
async def fetch(  # noqa: PLR0913 -- mirrors the KOSIS statisticsParameterData parameters
    ctx: Context,
    organization: str,
    table: str,
    cycle: Cycle,
    *,
    items: Sequence[str],
    levels: Sequence[Sequence[str]],
    start: str | None = None,
    end: str | None = None,
    latest: int | None = None,
    provider: str = PROVIDER,
) -> tuple[Datum, ...]:
    """Block ``kosis.data.fetch``: error ``30`` (no data) gives an empty tuple."""
    query = encode(
        organization,
        table,
        cycle,
        items=items,
        levels=levels,
        start=start,
        end=end,
        latest=latest,
    )
    return parse(await _http.get(ctx, provider, PATH, query))


__all__ = ["CYCLES", "PATH", "Classification", "Cycle", "Datum", "encode", "fetch", "parse"]
