from motif.agent.core.effects import state as effect_states
from motif.agent.core.effects.errors import IllegalTransition
from motif.agent.core.effects.state import EffectCertainty, EffectState

NOT_EXECUTED = EffectCertainty.NOT_EXECUTED.value
IN_PROGRESS = EffectCertainty.IN_PROGRESS.value
FAILED = EffectCertainty.FAILED.value
CONFIRMED = EffectCertainty.CONFIRMED.value
UNKNOWN = EffectCertainty.UNKNOWN.value
RETRY_SAFE_CERTAINTIES = frozenset({NOT_EXECUTED, FAILED})


def certainty_of_state(state: object) -> str:
    if not isinstance(state, str):
        return UNKNOWN
    try:
        known = EffectState(state)
    except ValueError:
        return UNKNOWN
    return effect_states.certainty_of_state(known).value


def certainty_of_error(error: BaseException) -> str | None:
    carried = getattr(error, "certainty", None)
    if isinstance(carried, str):
        return carried
    if not hasattr(error, "effect_id"):
        return None
    return certainty_of_state(getattr(error, "state", None))


def retry_safe_of_error(error: BaseException, *, context: object = None) -> bool:
    effect_id = getattr(error, "effect_id", None)
    reached: frozenset[str] = getattr(context, "effects_reached", frozenset())
    if reached - {effect_id}:
        return False
    carried = getattr(error, "retry_safe", None)
    if isinstance(carried, bool):
        return carried
    return certainty_of_error(error) in RETRY_SAFE_CERTAINTIES


def effect_fields(error: BaseException) -> dict[str, str | bool | None] | None:
    certainty = certainty_of_error(error)
    if certainty is None:
        return None
    effect_id = getattr(error, "effect_id", None)
    state = getattr(error, "state", None)
    return {
        "effect_id": effect_id if isinstance(effect_id, str) else None,
        "state": None if state is None else str(getattr(state, "value", state)),
        "certainty": str(certainty),
        "retry_safe": retry_safe_of_error(error),
    }


def install_hint(extra: str) -> str:
    return f"install the optional dependency with: pip install 'motif-agent[{extra}]'"


class SdkError(Exception): ...


class SdkWarning(UserWarning): ...


class ExperimentalWarning(SdkWarning):
    """A feature whose guarantees are not yet complete enough for production use."""


class EffectError(SdkError):
    effect_id: str | None = None
    state: EffectState | None = None
    _certainty: str | None = None

    @property
    def certainty(self) -> str:
        if self._certainty is not None:
            return self._certainty
        return certainty_of_state(self.state)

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
        certainty: str | None = None,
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
    "CONFIRMED",
    "EffectError",
    "EffectIdConflict",
    "ExperimentalWarning",
    "RETRY_SAFE_CERTAINTIES",
    "RunCapacityExceeded",
    "RunIdActive",
    "RuntimeClosed",
    "SdkError",
    "SdkWarning",
    "ToolOutcomeUnconfirmed",
    "VerifierSignatureError",
    "certainty_of_error",
    "certainty_of_state",
    "effect_fields",
    "install_hint",
    "retry_safe_of_error",
]
