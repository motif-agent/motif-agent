from collections.abc import Mapping, Sequence
from typing import Any

from motif.agent.blocks.track_state.service import DialogueState, next_state
from motif.agent.sdk import Context, block


@block(role="track_state", description="Update conversation slot state for one turn")
async def track_state(
    ctx: Context,
    state: DialogueState,
    updates: Mapping[str, Any],
    *,
    known: Sequence[str] | None = None,
    clear: Sequence[str] = (),
) -> DialogueState:
    return next_state(state, updates, known=known, clear=clear)
