"""Korean personal data retention with its articles: a decision aid, not legal advice."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.packs.privacy import retention as retention
    from motif.packs.privacy import verifiers as verifiers
    from motif.packs.privacy._pack import pack as pack
    from motif.packs.privacy.verifiers import RetentionVerifier as RetentionVerifier

EXPORTS: MappingProxyType[str, tuple[str, str | None]] = MappingProxyType(
    {
        "RetentionVerifier": ("motif.packs.privacy.verifiers", "RetentionVerifier"),
        "pack": ("motif.packs.privacy._pack", "pack"),
        "retention": ("motif.packs.privacy.retention", None),
        "verifiers": ("motif.packs.privacy.verifiers", None),
    }
)

__all__ = [
    "RetentionVerifier",
    "pack",
    "retention",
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
