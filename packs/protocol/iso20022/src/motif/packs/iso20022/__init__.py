"""ISO 20022 payment messages (pain.001, pacs.008, camt.053, pain.002), IBAN, BIC, LEI, ISO 4217."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.iso20022 import amount as amount
    from motif.packs.iso20022 import currency as currency
    from motif.packs.iso20022 import identifier as identifier
    from motif.packs.iso20022 import message as message
    from motif.packs.iso20022 import totals as totals
    from motif.packs.iso20022 import verifiers as verifiers
    from motif.packs.iso20022._pack import pack as pack
    from motif.packs.iso20022.verifiers import TotalsVerifier as TotalsVerifier

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "TotalsVerifier": ("motif.packs.iso20022.verifiers", "TotalsVerifier"),
        "amount": ("motif.packs.iso20022.amount", None),
        "currency": ("motif.packs.iso20022.currency", None),
        "identifier": ("motif.packs.iso20022.identifier", None),
        "message": ("motif.packs.iso20022.message", None),
        "pack": ("motif.packs.iso20022._pack", "pack"),
        "totals": ("motif.packs.iso20022.totals", None),
        "verifiers": ("motif.packs.iso20022.verifiers", None),
    }
)

__all__ = [
    "TotalsVerifier",
    "amount",
    "currency",
    "identifier",
    "message",
    "pack",
    "totals",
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
