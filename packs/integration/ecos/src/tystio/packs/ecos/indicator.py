"""The ECOS key statistics from ``KeyStatisticList``: the latest value of each headline series."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from tystio.agent.sdk import Context
from tystio.packs.ecos import _http, response
from tystio.packs.ecos._http import DEFAULT_COUNT, Language
from tystio.packs.ecos._pack import pack
from tystio.packs.ecos.transport import PROVIDER

MODULE = "packs/ecos/indicator.py"
SERVICE = "KeyStatisticList"


@dataclass(frozen=True)
class Indicator:
    group: str | None
    name: str
    value: Decimal | None
    period: str | None
    unit: str | None


def encode(*, language: Language = "kr", first: int = 1, count: int = DEFAULT_COUNT) -> str:
    return _http.address(MODULE, SERVICE, (), language=language, first=first, count=count)


def _indicator(row: Mapping[str, Any]) -> Indicator:
    return Indicator(
        group=response.text(row, "CLASS_NAME"),
        name=response.required(row, "KEYSTAT_NAME"),
        value=response.number(row, "DATA_VALUE"),
        period=response.text(row, "CYCLE"),
        unit=response.text(row, "UNIT_NAME"),
    )


def parse(payload: Any) -> tuple[Indicator, ...]:
    """Read ``KeyStatisticList``; ``period`` is the time of the value, as ECOS writes it."""
    rows, _ = response.extract(payload, SERVICE)
    return tuple(_indicator(row) for row in rows)


@pack.block(role="ecos.indicator.fetch", description="Read the ECOS key statistics.")
async def fetch(
    ctx: Context,
    *,
    language: Language = "kr",
    first: int = 1,
    count: int = DEFAULT_COUNT,
    provider: str = PROVIDER,
) -> tuple[Indicator, ...]:
    """Block ``ecos.indicator.fetch``: rows ``first`` to ``first + count - 1``."""
    path = encode(language=language, first=first, count=count)
    return parse(await _http.get(ctx, provider, path))


__all__ = ["SERVICE", "Indicator", "encode", "fetch", "parse"]
