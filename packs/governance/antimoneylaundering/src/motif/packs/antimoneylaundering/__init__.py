"""Korean anti-money laundering reports and due diligence: a decision aid, not legal advice."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.antimoneylaundering import currency as currency
    from motif.packs.antimoneylaundering import diligence as diligence
    from motif.packs.antimoneylaundering import suspicious as suspicious
    from motif.packs.antimoneylaundering import verifiers as verifiers
    from motif.packs.antimoneylaundering._pack import pack as pack
    from motif.packs.antimoneylaundering.verifiers import CurrencyVerifier as CurrencyVerifier

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "CurrencyVerifier": ("motif.packs.antimoneylaundering.verifiers", "CurrencyVerifier"),
        "currency": ("motif.packs.antimoneylaundering.currency", None),
        "diligence": ("motif.packs.antimoneylaundering.diligence", None),
        "pack": ("motif.packs.antimoneylaundering._pack", "pack"),
        "suspicious": ("motif.packs.antimoneylaundering.suspicious", None),
        "verifiers": ("motif.packs.antimoneylaundering.verifiers", None),
    }
)

__all__ = [
    "CurrencyVerifier",
    "currency",
    "diligence",
    "pack",
    "suspicious",
    "verifiers",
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
