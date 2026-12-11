"""The business pack with every block registered: the modules that declare blocks on it."""

from motif.packs.business import authenticity, status  # noqa: F401 -- importing them registers their blocks
from motif.packs.business._pack import pack as pack
