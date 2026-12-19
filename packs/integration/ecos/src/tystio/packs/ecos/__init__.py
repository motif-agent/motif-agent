"""ECOS, the Bank of Korea statistics service: register ``PROVIDER`` with ``KeyTransport``."""

from tystio.packs.ecos import indicator, item, response, series, table, transport
from tystio.packs.ecos._pack import pack
from tystio.packs.ecos.transport import ORIGIN, PROVIDER, KeyTransport

__all__ = [
    "ORIGIN",
    "PROVIDER",
    "KeyTransport",
    "indicator",
    "item",
    "pack",
    "response",
    "series",
    "table",
    "transport",
]
