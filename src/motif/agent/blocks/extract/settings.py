from motif.agent.blocks.extract.service import Patterns
from motif.agent.sdk.profile import Setting


def require_library(value: Patterns) -> None:
    if not hasattr(value, "items"):
        raise ValueError("blocks/extract/settings.py: must map type names to patterns")
    for name, expressions in value.items():
        if not isinstance(name, str) or not name:
            raise ValueError("blocks/extract/settings.py: type names must be non-empty strings")
        if isinstance(expressions, str) or not all(isinstance(e, str) for e in expressions):
            raise ValueError(
                f"blocks/extract/settings.py: type '{name}' must have a sequence of pattern strings"
            )


library: Setting[Patterns] = Setting("extract.library", check=require_library)

__all__ = ["library"]
