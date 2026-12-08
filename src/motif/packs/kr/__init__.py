"""The Korea locale pack.

``from motif.packs.kr import identifier, phone, patterns``. Agents get ``kr.identifier.validate``,
``kr.identifier.detect``, ``kr.phone.validate`` and ``kr.phone.normalize`` once an app includes
``pack``. ``patterns.PATTERNS`` adds Korean registration, passport and licence numbers to the
standard ``pii.mask`` patterns.
"""

from motif.agent.app.pack import Pack
from motif.packs.kr import _tools, identifier, patterns, phone

pack = Pack("kr", group="locale", locales=["KR"], languages=["ko"], license="Apache-2.0")
pack.tool(name="identifier.validate")(_tools.validate_identifier)
pack.tool(name="identifier.detect")(_tools.detect_identifiers)
pack.tool(name="phone.validate")(_tools.validate_phone)
pack.tool(name="phone.normalize")(_tools.normalize_phone)

__all__ = ["identifier", "pack", "patterns", "phone"]
