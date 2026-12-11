"""The Chinese language pack (simplified and traditional)."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.zh import date as date
    from motif.packs.zh import number as number
    from motif.packs.zh import period as period
    from motif.packs.zh import quantity as quantity
    from motif.packs.zh._pack import pack as pack
    from motif.packs.zh._pack import profile as profile

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "date": ("motif.packs.zh.date", None),
        "number": ("motif.packs.zh.number", None),
        "pack": ("motif.packs.zh._pack", "pack"),
        "period": ("motif.packs.zh.period", None),
        "profile": ("motif.packs.zh._pack", "profile"),
        "quantity": ("motif.packs.zh.quantity", None),
    }
)

__all__ = [
    "date",
    "number",
    "pack",
    "period",
    "profile",
    "quantity",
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
