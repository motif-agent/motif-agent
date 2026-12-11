"""OpenDART, the Korean disclosure service: register ``PROVIDER`` with ``KeyTransport``."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.dart import amount as amount
    from motif.packs.dart import corporation as corporation
    from motif.packs.dart import filing as filing
    from motif.packs.dart import response as response
    from motif.packs.dart import statement as statement
    from motif.packs.dart import transport as transport
    from motif.packs.dart._blocks import pack as pack
    from motif.packs.dart.transport import ORIGIN as ORIGIN
    from motif.packs.dart.transport import PROVIDER as PROVIDER
    from motif.packs.dart.transport import KeyTransport as KeyTransport

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "ORIGIN": ("motif.packs.dart.transport", "ORIGIN"),
        "PROVIDER": ("motif.packs.dart.transport", "PROVIDER"),
        "KeyTransport": ("motif.packs.dart.transport", "KeyTransport"),
        "amount": ("motif.packs.dart.amount", None),
        "corporation": ("motif.packs.dart.corporation", None),
        "filing": ("motif.packs.dart.filing", None),
        "pack": ("motif.packs.dart._blocks", "pack"),
        "response": ("motif.packs.dart.response", None),
        "statement": ("motif.packs.dart.statement", None),
        "transport": ("motif.packs.dart.transport", None),
    }
)

__all__ = [
    "ORIGIN",
    "PROVIDER",
    "KeyTransport",
    "amount",
    "corporation",
    "filing",
    "pack",
    "response",
    "statement",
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
