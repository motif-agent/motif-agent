from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any

from motif.agent.blocks.dispatch_tool.service import (
    Offered,
    dispatchable,
    is_offerable,
    require_depth_below_limit,
)
from motif.agent.sdk import Context, Registered, block

_dispatch_depth: ContextVar[int] = ContextVar("dispatch_depth", default=0)


@block(role="dispatch_tool", description="Run a tool, block or agent by name and arguments")
async def dispatch_tool(
    ctx: Context,
    tools: Mapping[str, Offered],
    name: str,
    effect_id: str,
    arguments: Mapping[str, Any],
) -> Any:
    if not effect_id:
        raise ValueError("blocks/dispatch_tool/block.py: effect_id: must not be empty")
    if not all(is_offerable(offered) for offered in tools.values()):
        raise ValueError(
            "blocks/dispatch_tool/block.py: tools: every value must be a registered tool, "
            "agent or block"
        )
    chosen = dispatchable(tools, name, ctx, arguments)
    if isinstance(chosen, Registered):
        return await chosen(ctx, effect_id, **arguments)
    depth = _dispatch_depth.get()
    require_depth_below_limit(depth)
    token = _dispatch_depth.set(depth + 1)
    try:
        return await chosen(ctx, **arguments)
    finally:
        _dispatch_depth.reset(token)
