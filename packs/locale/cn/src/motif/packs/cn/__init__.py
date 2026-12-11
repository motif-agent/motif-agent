"""The China locale pack."""

from motif.agent.app.pack import Pack
from motif.agent.blocks import pii
from motif.agent.sdk.profile import Profile
from motif.packs.cn import _tools, identifier, patterns, phone, postal

pack = Pack("cn", group="locale", locales=["CN"], languages=["zh"], license="Apache-2.0")
pack.tool(name="identifier.validate")(_tools.validate_identifier)
pack.tool(name="identifier.detect")(_tools.detect_identifiers)
pack.tool(name="identifier.mask")(_tools.mask_identifier)
pack.tool(name="phone.validate")(_tools.validate_phone)
pack.tool(name="phone.parse")(_tools.parse_phone)
pack.tool(name="phone.format")(_tools.format_phone)
pack.tool(name="postal.validate")(_tools.validate_postal)

profile = Profile("cn", {pii.patterns: patterns.PATTERNS})

__all__ = ["identifier", "pack", "patterns", "phone", "postal", "profile"]
