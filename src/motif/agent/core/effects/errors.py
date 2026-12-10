from motif.agent.core.effects.state import EffectCertainty, EffectState

MODULE = "core/effects/errors.py"


class IllegalTransition(Exception): ...


class EffectAlreadyRecorded(IllegalTransition):
    """A journal's refusal to begin an effect id it already holds."""

    def __init__(self, effect_id: str, *, module: str) -> None:
        super().__init__(f"{module}: effect: '{effect_id}' already has a record")
        self.effect_id = effect_id


class EffectRecordExists(IllegalTransition):
    def __init__(
        self,
        effect_id: str,
        *,
        journal_id: str,
        state: EffectState | None,
        certainty: EffectCertainty,
    ) -> None:
        shown = "none" if state is None else state.value
        recorded = (
            "already has a record"
            if journal_id == effect_id
            else f"is recorded in a later generation '{journal_id}'"
        )
        super().__init__(
            f"{MODULE}: effect: '{effect_id}' {recorded} in state {shown} ({certainty.value})"
        )
        self.effect_id = effect_id
        self.journal_id = journal_id
        self.state = state
        self.certainty = certainty


class AsyncHookRefused(Exception): ...


class JournalUnavailable(Exception):
    effect_id: str | None = None
    certainty: EffectCertainty | None = None

    @property
    def retry_safe(self) -> bool:
        return self.certainty == EffectCertainty.NOT_EXECUTED


class RetryNotSafe(Exception): ...


class DefinitelyNotExecuted(Exception): ...


class ToolOutcomeUnconfirmed(Exception):
    def __init__(self, effect_id: str, state: EffectState, *, module: str) -> None:
        super().__init__(f"{module}: tool: effect '{effect_id}' ended in state {state.value}")
        self.effect_id = effect_id
        self.state = state


def annotate(error: JournalUnavailable, effect_id: str, certainty: EffectCertainty) -> None:
    error.effect_id = effect_id
    error.certainty = certainty


__all__ = [
    "AsyncHookRefused",
    "DefinitelyNotExecuted",
    "EffectAlreadyRecorded",
    "EffectRecordExists",
    "IllegalTransition",
    "JournalUnavailable",
    "RetryNotSafe",
    "ToolOutcomeUnconfirmed",
]
