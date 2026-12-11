"""Office Open XML documents: body, text, tables, and ``DocxParser`` for ``document.parse``."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.docx import body as body
    from motif.packs.docx import table as table
    from motif.packs.docx import text as text
    from motif.packs.docx._pack import pack as pack
    from motif.packs.docx.parser import DocxParser as DocxParser

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "DocxParser": ("motif.packs.docx.parser", "DocxParser"),
        "body": ("motif.packs.docx.body", None),
        "pack": ("motif.packs.docx._pack", "pack"),
        "table": ("motif.packs.docx.table", None),
        "text": ("motif.packs.docx.text", None),
    }
)

__all__ = [
    "DocxParser",
    "body",
    "pack",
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
