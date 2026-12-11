"""The Korean language pack."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.ko import date as date
    from motif.packs.ko import hangul as hangul
    from motif.packs.ko import number as number
    from motif.packs.ko import period as period
    from motif.packs.ko import quantity as quantity
    from motif.packs.ko import text as text
    from motif.packs.ko._pack import pack as pack
    from motif.packs.ko._pack import profile as profile

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "date": ("motif.packs.ko.date", None),
        "hangul": ("motif.packs.ko.hangul", None),
        "number": ("motif.packs.ko.number", None),
        "pack": ("motif.packs.ko._pack", "pack"),
        "period": ("motif.packs.ko.period", None),
        "profile": ("motif.packs.ko._pack", "profile"),
        "quantity": ("motif.packs.ko.quantity", None),
        "text": ("motif.packs.ko.text", None),
    }
)

__all__ = [
    "date",
    "hangul",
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
