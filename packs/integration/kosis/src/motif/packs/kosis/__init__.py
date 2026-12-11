"""KOSIS, the Korean statistics portal: register ``PROVIDER`` with ``KeyTransport``."""

from motif.packs.kosis import data, response, table, transport
from motif.packs.kosis._pack import pack
from motif.packs.kosis.transport import ORIGIN, PROVIDER, KeyTransport

__all__ = ["ORIGIN", "PROVIDER", "KeyTransport", "data", "pack", "response", "table", "transport"]
