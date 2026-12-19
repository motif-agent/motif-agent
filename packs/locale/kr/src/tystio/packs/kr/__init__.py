"""The Korea locale pack."""

from tystio.agent.app.pack import Pack
from tystio.agent.blocks import pii
from tystio.agent.sdk.profile import Profile
from tystio.packs.kr import _tools, identifier, patterns, phone

pack = Pack("kr", group="locale", locales=["KR"], languages=["ko"], license="Apache-2.0")
pack.tool(name="identifier.validate", key_scope="call")(_tools.validate_identifier)
pack.tool(name="identifier.detect", key_scope="call")(_tools.detect_identifiers)
pack.tool(name="phone.validate", key_scope="call")(_tools.validate_phone)
pack.tool(name="phone.normalize", key_scope="call")(_tools.normalize_phone)

profile = Profile("kr", {pii.patterns: patterns.PATTERNS})

__all__ = ["identifier", "pack", "patterns", "phone", "profile"]
