from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.kernel.effects.ids import EffectIds
from tystio.agent.kernel.effects.state import EffectState, LookupResult
from tystio.agent.kernel.operation import OperationKind, Route

MODULE = "kernel/effects/outcome.py"


@dataclass(frozen=True)
class EffectOutcome:
    effect_id: str
    state: EffectState
    result: bytes | None
    cause: BaseException | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "effect_id", self.effect_id)


class MediatedContext(Protocol):
    @property
    def run_id(self) -> str: ...

    def effect_ids(self, label: str) -> EffectIds: ...

    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any: ...

    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome: ...


Lookup = Callable[[str], Awaitable[LookupResult]]


TransitionHook = Callable[[str, Route, EffectState], None]


AsyncTransitionHook = Callable[[str, Route, EffectState], Awaitable[None]]


__all__ = ["AsyncTransitionHook", "EffectOutcome", "Lookup", "MediatedContext", "TransitionHook"]
