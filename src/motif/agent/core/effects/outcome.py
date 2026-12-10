import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from motif.agent.core.effects.state import EffectState, LookupResult
from motif.agent.core.mediation.kernel import OperationKind, Route


@dataclass(frozen=True)
class EffectOutcome:
    effect_id: str
    state: EffectState
    result: bytes | None
    cause: BaseException | None = field(default=None, compare=False, repr=False)


class MediatedContext(Protocol):
    @property
    def run_id(self) -> str: ...

    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any: ...

    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome: ...


Lookup = Callable[[str], Awaitable[LookupResult]]
TransitionHook = Callable[[str, Route, EffectState], None]
AsyncTransitionHook = Callable[[str, Route, EffectState], Awaitable[None]]


class Transitions:
    """Calls the optional transition hook, awaiting it when it is asynchronous."""

    def __init__(self, hook: TransitionHook | AsyncTransitionHook | None) -> None:
        self._hook = hook

    @property
    def hooked(self) -> bool:
        return self._hook is not None

    @property
    def asynchronous(self) -> bool:
        return inspect.iscoroutinefunction(self._hook)

    async def announce(self, effect_id: str, state: EffectState, route: Route) -> None:
        if self._hook is None:
            return
        pending = self._hook(effect_id, route, state)
        if inspect.isawaitable(pending):
            await pending

    def notify(self, effect_id: str, state: EffectState, route: Route) -> None:
        if self._hook is not None:
            self._hook(effect_id, route, state)


__all__ = [
    "AsyncTransitionHook",
    "EffectOutcome",
    "Lookup",
    "MediatedContext",
    "TransitionHook",
]
