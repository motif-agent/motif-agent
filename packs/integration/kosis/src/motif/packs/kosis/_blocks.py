"""The kosis pack with every block registered: the modules that declare blocks on it."""

from motif.packs.kosis import data, table  # noqa: F401 -- importing them registers their blocks
from motif.packs.kosis._pack import pack as pack
