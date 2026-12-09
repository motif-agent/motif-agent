import re
import string
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from motif.agent.blocks.common import compiled_pattern
from motif.agent.sdk.profile import Setting

type Patterns = Mapping[str, Sequence[str]]

DEFAULT_MASK = "[{kind}]"
EMAIL = (r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}",)
CARD_NUMBER = (
    r"(?<!\d)(?:\d{15,16}"
    r"|\d{4}(?:[-\s]\d{4}){3}(?:[-\s]\d{3})?"
    r"|\d{4}[-\s]\d{6}[-\s]\d{4,5})(?!\d)",
)
DEFAULT_PATTERNS: Patterns = MappingProxyType({"email": EMAIL, "card_number": CARD_NUMBER})


@dataclass(frozen=True)
class PiiFinding:
    kind: str
    start: int
    end: int


@dataclass(frozen=True)
class Masked:
    text: str
    findings: tuple[PiiFinding, ...]


def require_usable_patterns(patterns: Patterns) -> None:
    if not patterns:
        raise ValueError("blocks/pii/service.py: patterns: must not be empty")
    for kind, expressions in patterns.items():
        if not kind:
            raise ValueError("blocks/pii/service.py: patterns: kind must not be empty")
        if not expressions:
            raise ValueError(f"blocks/pii/service.py: patterns: kind '{kind}' has no pattern")
        for expression in expressions:
            compiled_pattern(
                expression,
                f"blocks/pii/service.py: patterns: kind '{kind}' has an invalid pattern",
            )


def require_usable_mask(mask: str) -> None:
    try:
        fields = [
            (name, conversion, spec)
            for _, name, spec, conversion in string.Formatter().parse(mask)
            if name is not None
        ]
    except ValueError as error:
        raise ValueError(
            "blocks/pii/service.py: mask: may only use the {kind} placeholder"
        ) from error
    if any(field != ("kind", None, "") for field in fields):
        raise ValueError("blocks/pii/service.py: mask: may only use the {kind} placeholder")


def ascii_digits(text: str) -> str:
    """Every Unicode decimal digit as its ASCII digit; the length stays the same."""
    if text.isascii():
        return text
    return "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)


def detect(text: str, patterns: Patterns) -> tuple[PiiFinding, ...]:
    """Patterns match a copy with ASCII digits, so full-width or other-script digits are found."""
    view = ascii_digits(text)
    candidates = [
        PiiFinding(kind, match.start(), match.end())
        for kind, expressions in patterns.items()
        for expression in expressions
        for match in re.finditer(expression, view)
        if match.end() > match.start()
    ]
    candidates.sort(key=lambda finding: (finding.start, finding.start - finding.end))
    chosen: list[PiiFinding] = []
    covered_until = 0
    for finding in candidates:
        if finding.start >= covered_until:
            chosen.append(finding)
            covered_until = finding.end
    return tuple(chosen)


def masked_text(text: str, findings: Sequence[PiiFinding], mask: str) -> str:
    pieces: list[str] = []
    copied_until = 0
    for finding in findings:
        pieces.append(text[copied_until : finding.start])
        pieces.append(mask.format(kind=finding.kind))
        copied_until = finding.end
    pieces.append(text[copied_until:])
    return "".join(pieces)


patterns: Setting[Patterns] = Setting("pii.patterns", check=require_usable_patterns)
