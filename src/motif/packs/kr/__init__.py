"""The Korea locale pack.

``from motif.packs.kr import identifier, phone, patterns``. Agents get ``kr.identifier.validate``,
``kr.identifier.detect``, ``kr.phone.validate`` and ``kr.phone.normalize`` once an app includes
``pack``. ``patterns.PATTERNS`` adds Korean phone, registration, passport and licence numbers
to the standard ``pii.mask`` patterns; ``profile`` gives them to ``pii.mask`` and
``PiiVerifier`` for a whole runtime. With Korean text, merge it with the ``ko`` profile:
``Runtime.development(profile=Profile.merge(ko.profile, kr.profile))``.
"""

from motif.agent.app.pack import Pack
from motif.agent.blocks import pii
from motif.agent.sdk.profile import Profile
from motif.packs.kr import _tools, identifier, patterns, phone

pack = Pack("kr", group="locale", locales=["KR"], languages=["ko"], license="Apache-2.0")
pack.tool(name="identifier.validate")(_tools.validate_identifier)
pack.tool(name="identifier.detect")(_tools.detect_identifiers)
pack.tool(name="phone.validate")(_tools.validate_phone)
pack.tool(name="phone.normalize")(_tools.normalize_phone)

profile = Profile("kr", {pii.patterns: patterns.PATTERNS})

__all__ = ["identifier", "pack", "patterns", "phone", "profile"]
