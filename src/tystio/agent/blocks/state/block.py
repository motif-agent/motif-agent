from collections.abc import Mapping, Sequence
from typing import Any

from tystio.agent.blocks.state.service import DialogueState, next_state
from tystio.agent.sdk import Context, block


@block(role="state.track", description="Update conversation slot state for one turn")
async def track(
    ctx: Context,
    state: DialogueState,
    updates: Mapping[str, Any],
    *,
    known: Sequence[str] | None = None,
    clear: Sequence[str] = (),
) -> DialogueState:
    return next_state(state, updates, known=known, clear=clear)
