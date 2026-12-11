"""The United States locale pack."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.us import identifier as identifier
    from motif.packs.us import patterns as patterns
    from motif.packs.us import phone as phone
    from motif.packs.us import postal as postal
    from motif.packs.us import routing as routing
    from motif.packs.us._pack import pack as pack
    from motif.packs.us._pack import profile as profile

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "identifier": ("motif.packs.us.identifier", None),
        "pack": ("motif.packs.us._pack", "pack"),
        "patterns": ("motif.packs.us.patterns", None),
        "phone": ("motif.packs.us.phone", None),
        "postal": ("motif.packs.us.postal", None),
        "profile": ("motif.packs.us._pack", "profile"),
        "routing": ("motif.packs.us.routing", None),
    }
)

__all__ = [
    "identifier",
    "pack",
    "patterns",
    "phone",
    "postal",
    "profile",
    "routing",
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
