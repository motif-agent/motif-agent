"""The Korea locale pack."""

from motif.agent.packkit import Pack, Profile, pii_patterns
from motif.packs.kr import _tools, identifier, patterns, phone

pack = Pack("kr", group="locale", locales=["KR"], languages=["ko"], license="Apache-2.0")
pack.tool(name="identifier.validate")(_tools.validate_identifier)
pack.tool(name="identifier.detect")(_tools.detect_identifiers)
pack.tool(name="phone.validate")(_tools.validate_phone)
pack.tool(name="phone.normalize")(_tools.normalize_phone)

profile = Profile("kr", {pii_patterns: patterns.PATTERNS})

__all__ = ["identifier", "pack", "patterns", "phone", "profile"]
