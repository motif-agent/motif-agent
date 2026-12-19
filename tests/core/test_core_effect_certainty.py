from collections.abc import Iterator

from tystio.agent.kernel.effects.state import (
    LEGAL_TRANSITIONS,
    EffectCertainty,
    EffectState,
    certainty_of,
    certainty_of_state,
)

MAX_HISTORY = 9


def legal_histories() -> Iterator[tuple[EffectState, ...]]:
    pending: list[tuple[EffectState, ...]] = [(EffectState.INTENT_RECORDED,)]
    while pending:
        history = pending.pop()
        yield history
        if len(history) < MAX_HISTORY:
            pending.extend((*history, after) for after in LEGAL_TRANSITIONS[history[-1]])


def test_the_state_alone_never_claims_more_than_some_history_ending_in_it() -> None:
    answers: dict[EffectState, set[EffectCertainty]] = {}
    for history in legal_histories():
        answers.setdefault(history[-1], set()).add(certainty_of(history))
    for state, certainties in answers.items():
        agreed = next(iter(certainties)) if len(certainties) == 1 else EffectCertainty.UNKNOWN
        assert certainty_of_state(state) is agreed, state
    assert answers.keys() == set(EffectState)


def test_an_effect_abandoned_after_an_uncertain_dispatch_is_not_reported_retry_safe() -> None:
    history = (
        EffectState.INTENT_RECORDED,
        EffectState.AUTHORIZED,
        EffectState.DISPATCHED,
        EffectState.UNKNOWN,
        EffectState.AUTHORIZED,
        EffectState.ABANDONED,
    )
    assert certainty_of(history) is EffectCertainty.UNKNOWN
    assert certainty_of_state(EffectState.ABANDONED) is EffectCertainty.UNKNOWN
