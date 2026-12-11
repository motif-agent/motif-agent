"""KOSIS, the Korean statistics portal: register ``PROVIDER`` with ``KeyTransport``."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.kosis import data as data
    from motif.packs.kosis import response as response
    from motif.packs.kosis import table as table
    from motif.packs.kosis import transport as transport
    from motif.packs.kosis._blocks import pack as pack
    from motif.packs.kosis.transport import ORIGIN as ORIGIN
    from motif.packs.kosis.transport import PROVIDER as PROVIDER
    from motif.packs.kosis.transport import KeyTransport as KeyTransport

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "ORIGIN": ("motif.packs.kosis.transport", "ORIGIN"),
        "PROVIDER": ("motif.packs.kosis.transport", "PROVIDER"),
        "KeyTransport": ("motif.packs.kosis.transport", "KeyTransport"),
        "data": ("motif.packs.kosis.data", None),
        "pack": ("motif.packs.kosis._blocks", "pack"),
        "response": ("motif.packs.kosis.response", None),
        "table": ("motif.packs.kosis.table", None),
        "transport": ("motif.packs.kosis.transport", None),
    }
)

__all__ = [
    "ORIGIN",
    "PROVIDER",
    "KeyTransport",
    "data",
    "pack",
    "response",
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
