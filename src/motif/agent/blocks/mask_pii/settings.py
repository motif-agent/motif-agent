"""What a profile may set for ``pii.mask`` and ``PiiVerifier``."""

from motif.agent.blocks.mask_pii.service import Patterns, require_usable_patterns
from motif.agent.sdk.profile import Setting

patterns: Setting[Patterns] = Setting("pii.patterns", check=require_usable_patterns)

__all__ = ["patterns"]
