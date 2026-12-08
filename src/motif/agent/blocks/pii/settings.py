from motif.agent.blocks.pii.service import Patterns, require_usable_patterns
from motif.agent.sdk.profile import Setting

patterns: Setting[Patterns] = Setting("pii.patterns", check=require_usable_patterns)

__all__ = ["patterns"]
