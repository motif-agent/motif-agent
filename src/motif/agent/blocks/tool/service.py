import inspect
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from motif.agent.blocks.common import BlockInvalid
from motif.agent.sdk import Context, NodeKind, Registered, node_spec_of

MODULE = "blocks/tool/service.py"

MAX_DISPATCH_DEPTH = 4

type Offered = Callable[..., Awaitable[Any]]


class ToolDispatchInvalid(BlockInvalid): ...


def is_offerable(value: object) -> bool:
    if isinstance(value, Registered):
        return True
    spec = node_spec_of(value)
    return spec is not None and spec.kind in (NodeKind.AGENT, NodeKind.BLOCK)


def dispatchable(
    offered: Mapping[str, Offered], name: str, ctx: Context, arguments: Mapping[str, Any]
) -> Offered:
    if name not in offered:
        raise ToolDispatchInvalid(f"{MODULE}: name: '{name}' is not an offered tool")
    chosen = offered[name]
    try:
        if isinstance(chosen, Registered):
            inspect.signature(chosen.implementation).bind(**arguments)
        else:
            inspect.signature(chosen).bind(ctx, **arguments)
    except TypeError as error:
        raise ToolDispatchInvalid(
            f"{MODULE}: arguments: do not fit tool '{name}': {error}"
        ) from error
    return chosen


def checked_effect_id(module: str, offered: Offered, effect_id: str | None) -> str | None:
    """A registered tool may take ``effect_id`` over its declared key; a block or agent none."""
    if not isinstance(offered, Registered):
        if effect_id is not None:
            raise ValueError(f"{module}: effect_id: is only used with a registered tool")
        return None
    if effect_id is not None and (not isinstance(effect_id, str) or not effect_id):
        raise ValueError(f"{module}: effect_id: must be a non-empty string when given")
    return effect_id


def require_depth_below_limit(depth: int) -> None:
    if depth >= MAX_DISPATCH_DEPTH:
        raise ToolDispatchInvalid(
            f"{MODULE}: depth: nested dispatch is limited to {MAX_DISPATCH_DEPTH} levels"
        )
