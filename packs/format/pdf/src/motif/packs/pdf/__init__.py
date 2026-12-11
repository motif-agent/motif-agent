"""PDF on pypdf: page text, metadata, form fields, outline, and ``PdfParser`` for documents."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from motif.packs.pdf import _reader  # noqa: F401 -- names the pdf extra when pypdf is missing

if TYPE_CHECKING:
    from motif.packs.pdf import form as form
    from motif.packs.pdf import metadata as metadata
    from motif.packs.pdf import outline as outline
    from motif.packs.pdf import text as text
    from motif.packs.pdf._pack import pack as pack
    from motif.packs.pdf.parser import PdfParser as PdfParser

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "PdfParser": ("motif.packs.pdf.parser", "PdfParser"),
        "form": ("motif.packs.pdf.form", None),
        "metadata": ("motif.packs.pdf.metadata", None),
        "outline": ("motif.packs.pdf.outline", None),
        "pack": ("motif.packs.pdf._pack", "pack"),
        "text": ("motif.packs.pdf.text", None),
    }
)

__all__ = [
    "PdfParser",
    "form",
    "metadata",
    "outline",
    "pack",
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
