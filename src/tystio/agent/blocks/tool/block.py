from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any

from tystio.agent.blocks.tool.service import (
    Offered,
    checked_effect_id,
    dispatchable,
    is_offerable,
    require_depth_below_limit,
)
from tystio.agent.sdk import Context, Registered, block

MODULE = "blocks/tool/block.py"

_dispatch_depth: ContextVar[int] = ContextVar("dispatch_depth", default=0)


@block(role="tool.dispatch", description="Run a tool, block or agent by name and arguments")
async def dispatch(
    ctx: Context,
    tools: Mapping[str, Offered],
    name: str,
    *,
    arguments: Mapping[str, Any],
    effect_id: str | None = None,
) -> Any:
    """A registered tool runs under its declared key unless ``effect_id`` is given."""
    if not all(is_offerable(offered) for offered in tools.values()):
        raise ValueError(f"{MODULE}: tools: every value must be a registered tool, agent or block")
    chosen = dispatchable(tools, name, ctx, arguments)
    key = checked_effect_id(MODULE, chosen, effect_id)
    if isinstance(chosen, Registered):
        return await chosen.dispatch(ctx, (), arguments, effect_id=key)
    depth = _dispatch_depth.get()
    require_depth_below_limit(depth)
    token = _dispatch_depth.set(depth + 1)
    try:
        return await chosen(ctx, **arguments)
    finally:
        _dispatch_depth.reset(token)
