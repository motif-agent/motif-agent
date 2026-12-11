"""Office Open XML presentations: slides, text, tables, and ``PptxParser`` for documents."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.pptx import slide as slide
    from motif.packs.pptx import table as table
    from motif.packs.pptx import text as text
    from motif.packs.pptx._pack import pack as pack
    from motif.packs.pptx.parser import PptxParser as PptxParser

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "PptxParser": ("motif.packs.pptx.parser", "PptxParser"),
        "pack": ("motif.packs.pptx._pack", "pack"),
        "slide": ("motif.packs.pptx.slide", None),
        "table": ("motif.packs.pptx.table", None),
        "text": ("motif.packs.pptx.text", None),
    }
)

__all__ = [
    "PptxParser",
    "pack",
    "slide",
    "table",
    "text",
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
