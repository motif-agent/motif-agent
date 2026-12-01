from motif.agent.core import effects as _core_effects
from motif.agent.core.effects import EffectCertainty, EffectState, IllegalTransition

NOT_EXECUTED = EffectCertainty.NOT_EXECUTED.value
IN_PROGRESS = EffectCertainty.IN_PROGRESS.value
FAILED = EffectCertainty.FAILED.value
CONFIRMED = EffectCertainty.CONFIRMED.value
UNKNOWN = EffectCertainty.UNKNOWN.value
RETRY_SAFE_CERTAINTIES = frozenset({NOT_EXECUTED, FAILED})


def certainty_of_state(state: object) -> str:
    """The ``EffectCertainty`` value of an effect known only by its latest ``state``.

    Delegates to ``core.effects.certainty_of_state``, the one classification. A missing,
    unreadable or unrecognised state is ``"unknown"``: fail closed. Prefer the
    ``certainty`` an exception already carries; core computed it from the journal history.
    """
    if not isinstance(state, str):
        return UNKNOWN
    try:
        known = EffectState(state)
    except ValueError:
        return UNKNOWN
    return _core_effects.certainty_of_state(known).value


def certainty_of_error(error: BaseException) -> str | None:
    """The certainty an exception reports about its effect, or None if it is about none.

    Uses the ``certainty`` the exception carries (core computes it from the journal
    history) and otherwise derives it from its ``state``.
    """
    carried = getattr(error, "certainty", None)
    if isinstance(carried, str):
        return carried
    if not hasattr(error, "effect_id"):
        return None
    return certainty_of_state(getattr(error, "state", None))


def retry_safe_of_error(error: BaseException, *, context: object = None) -> bool:
    """True only when the error proves the effect did not run, so retrying is safe.

    Pass the run's ``context`` when deciding whether a whole request may be sent again: it
    is then also required that the run reached no other effect, since one may have run.
    """
    effect_id = getattr(error, "effect_id", None)
    reached: frozenset[str] = getattr(context, "effects_reached", frozenset())
    if reached - {effect_id}:
        return False
    carried = getattr(error, "retry_safe", None)
    if isinstance(carried, bool):
        return carried
    return certainty_of_error(error) in RETRY_SAFE_CERTAINTIES


def effect_fields(error: BaseException) -> dict[str, str | bool | None] | None:
    """The effect facts of ``error`` as plain JSON fields, or None when it is not about one.

    Returns ``effect_id``, ``state`` (its value), ``certainty`` (an ``EffectCertainty``
    value) and ``retry_safe``. Integrations (HTTP handlers, CLIs, log formatters) use this
    instead of re-deriving the classification. It reads only ids, states and certainties,
    never exception messages. Works for SDK ``EffectError`` and for core effect errors
    such as ``JournalUnavailable`` and ``EffectRecordExists``.
    """
    certainty = certainty_of_error(error)
    if certainty is None:
        return None
    effect_id = getattr(error, "effect_id", None)
    state = getattr(error, "state", None)
    return {
        "effect_id": effect_id if isinstance(effect_id, str) else None,
        "state": None if state is None else str(getattr(state, "value", state)),
        "certainty": str(getattr(certainty, "value", certainty)),
        "retry_safe": retry_safe_of_error(error),
    }


class SdkError(Exception): ...


class SdkWarning(UserWarning): ...


class EffectError(SdkError):
    """Base of every SDK error about one journaled effect.

    Catch it to handle any effect failure the same way, then decide from ``certainty``
    (an ``EffectCertainty`` value, computed by core from the journal):

    - ``not_executed`` or ``failed``: the side effect did not happen; ``retry_safe`` is
      True. Run it again with ``ctx.retry(..., effect_id=error.effect_id)``.
    - ``confirmed``: it happened. Do not run it again.
    - ``in_progress`` or ``unknown``: it may have happened. Do not retry under a new key.
      Check the provider, then settle it with ``runtime.resolve_effect(effect_id, outcome,
      operator=...)``, or use ``ctx.retry`` when the route declares
      ``RecoveryMode.IDEMPOTENT_KEY``.

    ``effect_id`` and ``state`` are None when they could not be read; ``certainty`` is
    then ``unknown``. Messages and these attributes never carry adapter or tool exception
    text; the original exception, when there is one, is kept as ``__cause__``.
    ``effect_fields(error)`` gives the same facts as JSON fields.

    A tool or adapter that knows its side effect did not happen (validation failed, the
    provider refused before acting) should raise ``DefinitelyNotExecuted``: the effect then
    ends FAILED and is retry-safe. Any other exception leaves it UNKNOWN.
    """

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
    """The effect id already has a journal record, so the effect was not run again.

    Read ``certainty`` to decide what to do next; see ``EffectError``.
    """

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


class RuntimeClosed(SdkError):
    """The runtime is closing or closed and refuses new runs.

    Nothing was started. Send the request to another instance or retry after a new runtime
    is up; FastAPI answers 503 with Retry-After.
    """


class RunIdActive(SdkError): ...


class RunCapacityExceeded(SdkError): ...


class VerifierSignatureError(SdkError): ...
