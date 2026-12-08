from collections.abc import Mapping
from typing import Any

from motif.agent.blocks.entity.service import Linked, link_by_master
from motif.agent.blocks.repository.master import MasterProvider
from motif.agent.sdk import Context, block


@block(role="entity.link", description="Link mentions to master codes")
async def link(
    ctx: Context,
    mention: str,
    kind: str,
    *,
    master: MasterProvider,
    minimum_score: float | None = None,
    parameters: Mapping[str, Any] | None = None,
) -> Linked:
    if not mention.strip():
        raise ValueError("blocks/entity/block.py: mention: must not be empty")
    if not kind.strip():
        raise ValueError("blocks/entity/block.py: kind: must not be empty")
    return await link_by_master(
        ctx, master, mention, kind, minimum_score=minimum_score, parameters=parameters or {}
    )
