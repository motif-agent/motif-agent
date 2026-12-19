"""The Japan locale pack."""

from tystio.agent.app.pack import Pack
from tystio.agent.blocks import pii
from tystio.agent.sdk.profile import Profile
from tystio.packs.jp import _tools, identifier, patterns, phone, postal

pack = Pack("jp", group="locale", locales=["JP"], languages=["ja"], license="Apache-2.0")
pack.tool(name="identifier.validate", key_scope="call")(_tools.validate_identifier)
pack.tool(name="identifier.detect", key_scope="call")(_tools.detect_identifiers)
pack.tool(name="identifier.mask", key_scope="call")(_tools.mask_identifier)
pack.tool(name="phone.validate", key_scope="call")(_tools.validate_phone)
pack.tool(name="phone.parse", key_scope="call")(_tools.parse_phone)
pack.tool(name="phone.format", key_scope="call")(_tools.format_phone)
pack.tool(name="postal.validate", key_scope="call")(_tools.validate_postal)
pack.tool(name="postal.detect", key_scope="call")(_tools.detect_postal)

profile = Profile("jp", {pii.patterns: patterns.PATTERNS})

__all__ = ["identifier", "pack", "patterns", "phone", "postal", "profile"]
