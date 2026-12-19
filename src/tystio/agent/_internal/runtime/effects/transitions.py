import inspect

from tystio.agent.kernel.effects.outcome import (
    AsyncTransitionHook,
    TransitionHook,
)
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.kernel.operation import Route

MODULE = "_internal/runtime/effects/transitions.py"


class Transitions:
    """Calls the optional transition hook, awaiting it when it is asynchronous."""

    def __init__(self, hook: TransitionHook | AsyncTransitionHook | None) -> None:
        self._hook = hook

    @property
    def hooked(self) -> bool:
        return self._hook is not None

    async def announce(self, effect_id: str, state: EffectState, route: Route) -> None:
        if self._hook is None:
            return
        pending = self._hook(effect_id, route, state)
        if inspect.isawaitable(pending):
            await pending


__all__ = []
