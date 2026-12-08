from motif.agent.blocks.mask_pii.service import (
    DEFAULT_MASK,
    DEFAULT_PATTERNS,
    Masked,
    Patterns,
    find_pii,
    masked_text,
    require_usable_mask,
    require_usable_patterns,
)
from motif.agent.blocks.mask_pii.settings import patterns as patterns_setting
from motif.agent.sdk import Context, block


@block(
    role="mask_pii",
    description="Detect and mask personal data with a clear format",
    settings=[patterns_setting],
)
async def mask_pii(
    ctx: Context, text: str, *, patterns: Patterns = DEFAULT_PATTERNS, mask: str = DEFAULT_MASK
) -> Masked:
    if not isinstance(text, str):
        raise ValueError("blocks/mask_pii/block.py: text: must be a string")
    require_usable_patterns(patterns)
    require_usable_mask(mask)
    findings = find_pii(text, patterns)
    return Masked(masked_text(text, findings, mask), findings)
