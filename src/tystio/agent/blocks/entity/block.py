from collections.abc import Mapping
from typing import Any

from tystio.agent.blocks.common import require_bounded_text
from tystio.agent.blocks.entity.service import Linked, link_by_master
from tystio.agent.blocks.repository.master import MasterProvider
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.sdk import Context, block

MODULE = "blocks/entity/block.py"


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
    require_nonempty_text(MODULE, "mention", mention)
    require_bounded_text(MODULE, "mention", mention)
    require_nonempty_text(MODULE, "kind", kind)
    return await link_by_master(
        ctx, master, mention, kind, minimum_score=minimum_score, parameters=parameters or {}
    )
