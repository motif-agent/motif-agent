"""ECOS, the Bank of Korea statistics service: register ``PROVIDER`` with ``KeyTransport``."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.ecos import indicator as indicator
    from motif.packs.ecos import item as item
    from motif.packs.ecos import response as response
    from motif.packs.ecos import series as series
    from motif.packs.ecos import table as table
    from motif.packs.ecos import transport as transport
    from motif.packs.ecos._blocks import pack as pack
    from motif.packs.ecos.transport import ORIGIN as ORIGIN
    from motif.packs.ecos.transport import PROVIDER as PROVIDER
    from motif.packs.ecos.transport import KeyTransport as KeyTransport

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "ORIGIN": ("motif.packs.ecos.transport", "ORIGIN"),
        "PROVIDER": ("motif.packs.ecos.transport", "PROVIDER"),
        "KeyTransport": ("motif.packs.ecos.transport", "KeyTransport"),
        "indicator": ("motif.packs.ecos.indicator", None),
        "item": ("motif.packs.ecos.item", None),
        "pack": ("motif.packs.ecos._blocks", "pack"),
        "response": ("motif.packs.ecos.response", None),
        "series": ("motif.packs.ecos.series", None),
        "table": ("motif.packs.ecos.table", None),
        "transport": ("motif.packs.ecos.transport", None),
    }
)

__all__ = [
    "ORIGIN",
    "PROVIDER",
    "KeyTransport",
    "indicator",
    "item",
    "pack",
    "response",
    "series",
    "table",
    "transport",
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
