"""Decimal interest, repayment, NPV and IRR; rates are fractions (0.05 is 5%)."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.finance import loan as loan
    from motif.packs.finance import valuation as valuation
    from motif.packs.finance._pack import pack as pack

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "loan": ("motif.packs.finance.loan", None),
        "pack": ("motif.packs.finance._pack", "pack"),
        "valuation": ("motif.packs.finance.valuation", None),
    }
)

__all__ = [
    "loan",
    "pack",
    "valuation",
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
