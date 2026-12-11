"""The China locale pack."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.cn import identifier as identifier
    from motif.packs.cn import patterns as patterns
    from motif.packs.cn import phone as phone
    from motif.packs.cn import postal as postal
    from motif.packs.cn._pack import pack as pack
    from motif.packs.cn._pack import profile as profile

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "identifier": ("motif.packs.cn.identifier", None),
        "pack": ("motif.packs.cn._pack", "pack"),
        "patterns": ("motif.packs.cn.patterns", None),
        "phone": ("motif.packs.cn.phone", None),
        "postal": ("motif.packs.cn.postal", None),
        "profile": ("motif.packs.cn._pack", "profile"),
    }
)

__all__ = [
    "identifier",
    "pack",
    "patterns",
    "phone",
    "postal",
    "profile",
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
