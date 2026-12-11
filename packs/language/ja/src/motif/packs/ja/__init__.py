"""The Japanese language pack."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.ja import date as date
    from motif.packs.ja import number as number
    from motif.packs.ja import period as period
    from motif.packs.ja import quantity as quantity
    from motif.packs.ja import text as text
    from motif.packs.ja._pack import pack as pack
    from motif.packs.ja._pack import profile as profile

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "date": ("motif.packs.ja.date", None),
        "number": ("motif.packs.ja.number", None),
        "pack": ("motif.packs.ja._pack", "pack"),
        "period": ("motif.packs.ja.period", None),
        "profile": ("motif.packs.ja._pack", "profile"),
        "quantity": ("motif.packs.ja.quantity", None),
        "text": ("motif.packs.ja.text", None),
    }
)

__all__ = [
    "date",
    "number",
    "pack",
    "period",
    "profile",
    "quantity",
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
