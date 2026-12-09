from collections.abc import Mapping, Sequence

from motif.agent.blocks.clarify.service import Clarification, Slot, questions_for_missing
from motif.agent.core.checks import require_count
from motif.agent.sdk import Context, block

MODULE = "blocks/clarify/block.py"


def require_consistent_arguments(required: Sequence[Slot], limit: int) -> None:
    names = [slot.name for slot in required]
    if len(set(names)) != len(names):
        raise ValueError(f"{MODULE}: required: slot names must be unique")
    if any(not slot.question.strip() for slot in required):
        raise ValueError(f"{MODULE}: required: every slot needs a question")
    require_count("blocks/clarify/block.py", "limit", limit, at_least=1)


@block(role="clarify", description="Ask back for missing required values")
async def clarify(
    ctx: Context,
    required: Sequence[Slot],
    filled: Mapping[str, object],
    *,
    limit: int = 1,
) -> Clarification:
    require_consistent_arguments(required, limit)
    return questions_for_missing(required, filled, limit)
