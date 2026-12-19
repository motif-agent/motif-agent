"""Mask findings in place, the way the pii block writes them, for tests of a locale's patterns."""

from collections.abc import Sequence

from tystio.agent.blocks.pii import PiiFinding


def masked_text(text: str, findings: Sequence[PiiFinding], mask: str) -> str:
    pieces: list[str] = []
    copied_until = 0
    for finding in findings:
        pieces.append(text[copied_until : finding.start])
        pieces.append(mask.format(kind=finding.kind))
        copied_until = finding.end
    pieces.append(text[copied_until:])
    return "".join(pieces)
