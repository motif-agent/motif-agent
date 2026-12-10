import re
import string
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType

from motif.agent.blocks.common import compiled_pattern, require_text
from motif.agent.sdk.profile import Setting

MODULE = "blocks/pii/service.py"

type Patterns = Mapping[str, Sequence[str]]

DEFAULT_MASK = "[{kind}]"
EMAIL = (r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}",)
CARD_NUMBER = (
    r"(?<![0-9])(?:[0-9]{13,19}"
    r"|[0-9]{4}(?:[-.\s][0-9]{4}){3}(?:[-.\s][0-9]{3})?"
    r"|[0-9]{4}[-.\s][0-9]{6}[-.\s][0-9]{4,5})(?![0-9])",
)
CARD_KIND = "card_number"
DEFAULT_PATTERNS: Patterns = MappingProxyType({"email": EMAIL, CARD_KIND: CARD_NUMBER})
LUHN_DOUBLED = (0, 2, 4, 6, 8, 1, 3, 5, 7, 9)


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
        raise ValueError(f"{MODULE}: patterns: must not be empty")
    for kind, expressions in patterns.items():
        if not kind:
            raise ValueError(f"{MODULE}: patterns: kind must not be empty")
        if not expressions:
            raise ValueError(f"{MODULE}: patterns: kind '{kind}' has no pattern")
        for expression in expressions:
            compiled_pattern(
                expression,
                f"{MODULE}: patterns: kind '{kind}' has an invalid pattern",
            )


def require_usable_mask(mask: str) -> None:
    try:
        fields = [
            (name, conversion, spec)
            for _, name, spec, conversion in string.Formatter().parse(mask)
            if name is not None
        ]
    except ValueError as error:
        raise ValueError(f"{MODULE}: mask: may only use the {{kind}} placeholder") from error
    if any(field != ("kind", None, "") for field in fields):
        raise ValueError(f"{MODULE}: mask: may only use the {{kind}} placeholder")


def ascii_digits(text: str) -> str:
    """Every Unicode decimal digit as its ASCII digit; the length stays the same."""
    if text.isascii():
        return text
    return "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)


def passes_luhn(digits: str) -> bool:
    total = sum(
        LUHN_DOUBLED[int(digit)] if position % 2 else int(digit)
        for position, digit in enumerate(reversed(digits))
    )
    return total % 10 == 0


def is_finding(kind: str, matched: str) -> bool:
    """A card_number written as digits alone must pass the Luhn check; grouped ones need not."""
    if not matched or kind != CARD_KIND or not (matched.isascii() and matched.isdigit()):
        return bool(matched)
    return passes_luhn(matched)


def detect(text: str, patterns: Patterns) -> tuple[PiiFinding, ...]:
    """Matches ASCII digits; unseparated card numbers need Luhn; an overlap keeps its rest."""
    require_text(MODULE, "text", text)
    view = ascii_digits(text)
    candidates = [
        PiiFinding(kind, match.start(), match.end())
        for kind, expressions in patterns.items()
        for expression in expressions
        for match in re.finditer(expression, view)
        if is_finding(kind, match.group())
    ]
    candidates.sort(key=lambda finding: (finding.start, finding.start - finding.end))
    chosen: list[PiiFinding] = []
    covered_until = 0
    for finding in candidates:
        if finding.end > covered_until:
            chosen.append(replace(finding, start=max(finding.start, covered_until)))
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
