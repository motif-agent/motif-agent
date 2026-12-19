"""KOSIS, the Korean statistics portal: register ``PROVIDER`` with ``KeyTransport``."""

from tystio.packs.kosis import data, response, table, transport
from tystio.packs.kosis._pack import pack
from tystio.packs.kosis.transport import ORIGIN, PROVIDER, KeyTransport

__all__ = ["ORIGIN", "PROVIDER", "KeyTransport", "data", "pack", "response", "table", "transport"]
