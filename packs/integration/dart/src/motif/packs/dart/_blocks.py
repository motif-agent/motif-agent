"""The dart pack with every block registered: the modules that declare blocks on it."""

from motif.packs.dart import filing, statement  # noqa: F401 -- importing them registers their blocks
from motif.packs.dart._pack import pack as pack
