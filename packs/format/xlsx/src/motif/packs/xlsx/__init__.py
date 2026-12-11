"""Office Open XML spreadsheets: sheets, tables, and ``XlsxParser`` for ``document.parse``."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.xlsx import sheet as sheet
    from motif.packs.xlsx import table as table
    from motif.packs.xlsx._pack import pack as pack
    from motif.packs.xlsx.parser import XlsxParser as XlsxParser

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "XlsxParser": ("motif.packs.xlsx.parser", "XlsxParser"),
        "pack": ("motif.packs.xlsx._pack", "pack"),
        "sheet": ("motif.packs.xlsx.sheet", None),
        "table": ("motif.packs.xlsx.table", None),
    }
)

__all__ = [
    "XlsxParser",
    "pack",
    "sheet",
    "table",
]


def __getattr__(name: str) -> Any:
    """Load a public name on first use, so importing one module does not load the app."""
    if name not in EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, attribute = EXPORTS[name]
    found = import_module(module)
    value = found if attribute is None else getattr(found, attribute)
    globals()[name] = value
    return value
