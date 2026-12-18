from motif.agent.kernel.effects import state as effect_states
from motif.agent.kernel.effects.errors import IllegalTransition
from motif.agent.kernel.effects.state import EffectCertainty, EffectState

RETRY_SAFE_CERTAINTIES = frozenset({EffectCertainty.NOT_EXECUTED, EffectCertainty.FAILED})


def recorded_certainty(state: object) -> EffectCertainty:
    """What a recorded effect state says about execution; anything unreadable is UNKNOWN."""
    if not isinstance(state, str):
        return EffectCertainty.UNKNOWN
    try:
        known = EffectState(state)
    except ValueError:
        return EffectCertainty.UNKNOWN
    return effect_states.certainty_of_state(known)


def _certainty_of_error(error: BaseException) -> EffectCertainty | None:
    carried = getattr(error, "certainty", None)
    if isinstance(carried, str):
        try:
            return EffectCertainty(carried)
        except ValueError:
            return EffectCertainty.UNKNOWN
    if not hasattr(error, "effect_id"):
        return None
    return recorded_certainty(getattr(error, "state", None))


def retry_safe_of_error(
    error: BaseException, *, effects_reached: frozenset[str] = frozenset()
) -> bool:
    effect_id = getattr(error, "effect_id", None)
    if effects_reached - {effect_id}:
        return False
    carried = getattr(error, "retry_safe", None)
    if isinstance(carried, bool):
        return carried
    return _certainty_of_error(error) in RETRY_SAFE_CERTAINTIES


def effect_fields(error: BaseException) -> dict[str, str | bool | None] | None:
    certainty = _certainty_of_error(error)
    if certainty is None:
        return None
    effect_id = getattr(error, "effect_id", None)
    state = getattr(error, "state", None)
    return {
        "effect_id": effect_id if isinstance(effect_id, str) else None,
        "state": None if state is None else str(getattr(state, "value", state)),
        "certainty": certainty.value,
        "retry_safe": retry_safe_of_error(error),
    }


def install_hint(extra: str) -> str:
    return f"install the optional dependency with: pip install 'motif-agent[{extra}]'"


class SdkError(Exception): ...


class SdkWarning(UserWarning): ...


class EffectError(SdkError):
    effect_id: str | None = None
    state: EffectState | None = None
    _certainty: EffectCertainty | None = None

    @property
    def certainty(self) -> EffectCertainty:
        if self._certainty is not None:
            return self._certainty
        return recorded_certainty(self.state)

    @property
    def retry_safe(self) -> bool:
        return self.certainty in RETRY_SAFE_CERTAINTIES


class EffectIdConflict(IllegalTransition, EffectError):
    def __init__(
        self,
        message: str,
        *,
        effect_id: str | None = None,
        state: EffectState | None = None,
        certainty: EffectCertainty | None = None,
    ) -> None:
        super().__init__(message)
        self.effect_id = effect_id
        self.state = state
        self._certainty = certainty


class ToolOutcomeUnconfirmed(EffectError):
    effect_id: str
    state: EffectState

    def __init__(self, effect_id: str, state: EffectState, *, module: str) -> None:
        super().__init__(f"{module}: tool: effect '{effect_id}' ended in state {state.value}")
        self.effect_id = effect_id
        self.state = state


class RuntimeClosed(SdkError): ...


class RunIdActive(SdkError): ...


class RunCapacityExceeded(SdkError): ...


class VerifierSignatureError(SdkError): ...


__all__ = [
    "EffectError",
    "EffectIdConflict",
    "RETRY_SAFE_CERTAINTIES",
    "RunCapacityExceeded",
    "RunIdActive",
    "RuntimeClosed",
    "SdkError",
    "SdkWarning",
    "ToolOutcomeUnconfirmed",
    "VerifierSignatureError",
    "effect_fields",
    "install_hint",
    "recorded_certainty",
    "retry_safe_of_error",
]
