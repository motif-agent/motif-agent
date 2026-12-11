"""The ecos pack with every block registered: the modules that declare blocks on it."""

from motif.packs.ecos import indicator, item, series, table  # noqa: F401 -- importing them registers their blocks
from motif.packs.ecos._pack import pack as pack
