import functools
import json
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol

from motif.agent.core.digest import canonical_bytes, strict_json
from motif.agent.core.effects.outcome import MediatedContext as MediatedContext
from motif.agent.core.effects.registry import effect_ids_for
from motif.agent.core.mediation.kernel import Adapter, Operation, OperationKind, Route
from motif.agent.core.values import json_value

MODULE = "bridge/tools.py"
AUTHORIZED = MappingProxyType({"authorized": True})

InputCheck = Callable[[Mapping[str, Any]], None]


class MediatedTool(Protocol):
    @property
    def implementation(self) -> Callable[..., Awaitable[Any]]: ...

    @property
    def route(self) -> tuple[Any, str, str]: ...

    def __call__(
        self, ctx: Any, effect_id: str, /, *args: Any, **kwargs: Any
    ) -> Awaitable[Any]: ...


def mediated_function(
    ctx: MediatedContext, tool: MediatedTool
) -> Callable[..., Coroutine[Any, Any, str]]:
    _, resource, action = tool.route
    effect_ids = effect_ids_for(ctx, f"{resource}.{action}")

    @functools.wraps(tool.implementation)
    async def run(*args: Any, **kwargs: Any) -> str:
        value = await tool(ctx, next(effect_ids), *args, **kwargs)
        return value if isinstance(value, str) else _result_text(value)

    return run


def _result_text(value: Any) -> str:
    """``json_value`` text; NaN or Infinity is refused, as in the CLI, not sent as a bare token."""
    try:
        return json.dumps(json_value(value), ensure_ascii=False, allow_nan=False)
    except ValueError as error:
        raise ValueError(
            f"{MODULE}: result: holds NaN or Infinity, which JSON cannot carry; "
            "return such a number as text"
        ) from error


@dataclass(frozen=True)
class ExternalToolRoute:
    route: Route
    check: InputCheck

    @property
    def adapter(self) -> Adapter:
        return self._authorize

    async def _authorize(self, content: bytes, operation: Operation) -> bytes:
        value = strict_json(content)
        if not isinstance(value, dict):
            raise ValueError(f"{MODULE}: input: must be a JSON object")
        self.check(value)
        return canonical_bytes(dict(AUTHORIZED))


class ExternalTools:
    def __init__(self, resource: str, checks: Mapping[str, InputCheck]) -> None:
        if not resource:
            raise ValueError(f"{MODULE}: resource: must be non-empty")
        self.resource = resource
        self.providers = tuple(
            ExternalToolRoute(self.route(name), check) for name, check in checks.items()
        )

    def route(self, name: str) -> Route:
        return (OperationKind.INVOKE, self.resource, name)

    async def authorize(self, ctx: MediatedContext, name: str, value: Mapping[str, Any]) -> None:
        await ctx.invoke(*self.route(name), dict(value))


__all__ = ["ExternalToolRoute", "ExternalTools", "InputCheck", "MediatedTool", "mediated_function"]
