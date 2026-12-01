import inspect
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from motif.agent.blocks.common import BlockInvalid
from motif.agent.sdk import Context, NodeKind, Registered, node_spec_of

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
        raise ToolDispatchInvalid(
            f"blocks/dispatch_tool/service.py: name: '{name}' is not an offered tool"
        )
    chosen = offered[name]
    try:
        if isinstance(chosen, Registered):
            inspect.signature(chosen.implementation).bind(**arguments)
        else:
            inspect.signature(chosen).bind(ctx, **arguments)
    except TypeError as error:
        raise ToolDispatchInvalid(
            f"blocks/dispatch_tool/service.py: arguments: do not fit tool '{name}': {error}"
        ) from error
    return chosen


def require_depth_below_limit(depth: int) -> None:
    if depth >= MAX_DISPATCH_DEPTH:
        raise ToolDispatchInvalid(
            f"blocks/dispatch_tool/service.py: depth: nested dispatch is limited to "
            f"{MAX_DISPATCH_DEPTH} levels"
        )
