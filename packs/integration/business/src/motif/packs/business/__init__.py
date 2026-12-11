"""Business registration lookups at the National Tax Service through data.go.kr."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.business import authenticity as authenticity
    from motif.packs.business import number as number
    from motif.packs.business import response as response
    from motif.packs.business import status as status
    from motif.packs.business import transport as transport
    from motif.packs.business._blocks import pack as pack
    from motif.packs.business.transport import ORIGIN as ORIGIN
    from motif.packs.business.transport import PROVIDER as PROVIDER
    from motif.packs.business.transport import KeyTransport as KeyTransport

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "ORIGIN": ("motif.packs.business.transport", "ORIGIN"),
        "PROVIDER": ("motif.packs.business.transport", "PROVIDER"),
        "KeyTransport": ("motif.packs.business.transport", "KeyTransport"),
        "authenticity": ("motif.packs.business.authenticity", None),
        "number": ("motif.packs.business.number", None),
        "pack": ("motif.packs.business._blocks", "pack"),
        "response": ("motif.packs.business.response", None),
        "status": ("motif.packs.business.status", None),
        "transport": ("motif.packs.business.transport", None),
    }
)

__all__ = [
    "ORIGIN",
    "PROVIDER",
    "KeyTransport",
    "authenticity",
    "number",
    "pack",
    "response",
    "status",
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
