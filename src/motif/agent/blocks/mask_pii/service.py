import re
import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from motif.agent.blocks.common import compiled_pattern

type Patterns = Mapping[str, Sequence[str]]

DEFAULT_MASK = "[{kind}]"
EMAIL = (r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}",)
CARD_NUMBER = (
    r"(?<!\d)(?:\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}"
    r"|3[47]\d{2}[-\s]?\d{6}[-\s]?\d{5}"
    r"|3(?:0[0-5]|[68]\d)\d[-\s]?\d{6}[-\s]?\d{4})(?!\d)",
)
# Patterns that hold in every country. Country patterns come from locale packs.
GLOBAL_PATTERNS: Patterns = MappingProxyType({"email": EMAIL, "card_number": CARD_NUMBER})
# The default since before packs, Korean numbers included. Their public home is
# motif.packs.kr.patterns; they stay here, listed in scripts/check_boundary.py, until 1.0.
DEFAULT_PATTERNS: Patterns = MappingProxyType(
    {
        "mobile_phone": (
            r"(?<!\d)(?:\+82[-.\s]?1[016789]|01[016789])[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)",
        ),
        "resident_number": (
            r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[-\s]?[1-8]\d{6}(?!\d)",
        ),
        "email": EMAIL,
        "landline_phone": (
            r"(?<!\d)(?:\+82[-.\s]?|0)(?:2|[3-6][1-5]|70)[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)",
        ),
        "card_number": CARD_NUMBER,
    }
)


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
        raise ValueError("blocks/mask_pii/service.py: patterns: must not be empty")
    for kind, expressions in patterns.items():
        if not kind:
            raise ValueError("blocks/mask_pii/service.py: patterns: kind must not be empty")
        if not expressions:
            raise ValueError(f"blocks/mask_pii/service.py: patterns: kind '{kind}' has no pattern")
        for expression in expressions:
            compiled_pattern(
                expression,
                f"blocks/mask_pii/service.py: patterns: kind '{kind}' has an invalid pattern",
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
            "blocks/mask_pii/service.py: mask: may only use the {kind} placeholder"
        ) from error
    if any(field != ("kind", None, "") for field in fields):
        raise ValueError("blocks/mask_pii/service.py: mask: may only use the {kind} placeholder")


def find_pii(text: str, patterns: Patterns) -> tuple[PiiFinding, ...]:
    candidates = [
        PiiFinding(kind, match.start(), match.end())
        for kind, expressions in patterns.items()
        for expression in expressions
        for match in re.finditer(expression, text)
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
