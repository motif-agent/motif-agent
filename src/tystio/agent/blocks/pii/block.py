from tystio.agent.blocks.common import require_bounded_text
from tystio.agent.blocks.pii.service import (
    DEFAULT_MASK,
    DEFAULT_PATTERNS,
    Masked,
    Patterns,
    detect,
    masked_text,
    require_usable_mask,
    require_usable_patterns,
)
from tystio.agent.blocks.pii.service import patterns as patterns_setting
from tystio.agent.sdk import Context, block

MODULE = "blocks/pii/block.py"


@block(
    role="pii.mask",
    description="Detect and mask personal data with a clear format",
    settings=[patterns_setting],
)
async def mask(
    ctx: Context, text: str, *, patterns: Patterns = DEFAULT_PATTERNS, mask: str = DEFAULT_MASK
) -> Masked:
    require_bounded_text(MODULE, "text", text)
    require_usable_patterns(patterns)
    require_usable_mask(mask)
    findings = detect(text, patterns)
    return Masked(masked_text(text, findings, mask), findings)
