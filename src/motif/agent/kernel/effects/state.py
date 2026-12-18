from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum
from types import MappingProxyType
from typing import assert_never

MODULE = "kernel/effects/state.py"


class EffectState(StrEnum):
    INTENT_RECORDED = "intent_recorded"
    AUTHORIZED = "authorized"
    DISPATCHED = "dispatched"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    UNKNOWN = "unknown"
    HUMAN_REVIEW = "human_review"
    ABANDONED = "abandoned"


LEGAL_TRANSITIONS: Mapping[EffectState, frozenset[EffectState]] = MappingProxyType(
    {
        EffectState.INTENT_RECORDED: frozenset({EffectState.AUTHORIZED, EffectState.ABANDONED}),
        EffectState.AUTHORIZED: frozenset({EffectState.DISPATCHED, EffectState.ABANDONED}),
        EffectState.DISPATCHED: frozenset(
            {EffectState.CONFIRMED, EffectState.FAILED, EffectState.UNKNOWN}
        ),
        EffectState.UNKNOWN: frozenset(
            {
                EffectState.CONFIRMED,
                EffectState.FAILED,
                EffectState.HUMAN_REVIEW,
                EffectState.AUTHORIZED,
            }
        ),
        EffectState.FAILED: frozenset({EffectState.AUTHORIZED}),
        EffectState.CONFIRMED: frozenset(),
        EffectState.HUMAN_REVIEW: frozenset(),
        EffectState.ABANDONED: frozenset(),
    }
)


class RecoveryMode(StrEnum):
    IDEMPOTENT_KEY = "idempotent_key"
    STATUS_LOOKUP = "status_lookup"
    NONE = "none"


class LookupResult(StrEnum):
    APPLIED = "applied"
    NOT_APPLIED = "not_applied"
    UNCERTAIN = "uncertain"


class EffectCertainty(StrEnum):
    NOT_EXECUTED = "not_executed"
    IN_PROGRESS = "in_progress"
    FAILED = "failed"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


UNFINISHED_STATES = frozenset(
    {EffectState.INTENT_RECORDED, EffectState.AUTHORIZED, EffectState.DISPATCHED}
)


PRE_DISPATCH_STATES = frozenset({EffectState.INTENT_RECORDED, EffectState.AUTHORIZED})


UNCERTAIN_STATES = frozenset({EffectState.UNKNOWN, EffectState.HUMAN_REVIEW})


SETTLED_STATES = frozenset({EffectState.CONFIRMED, EffectState.FAILED, EffectState.ABANDONED})


DISCARDABLE_CALL_STATES = SETTLED_STATES


RESOLUTION_TARGETS = (EffectState.CONFIRMED, EffectState.FAILED, EffectState.HUMAN_REVIEW)


STATE_CERTAINTY: Mapping[EffectState, EffectCertainty] = MappingProxyType(
    {
        EffectState.INTENT_RECORDED: EffectCertainty.IN_PROGRESS,
        EffectState.AUTHORIZED: EffectCertainty.UNKNOWN,
        EffectState.DISPATCHED: EffectCertainty.UNKNOWN,
        EffectState.ABANDONED: EffectCertainty.UNKNOWN,
        EffectState.FAILED: EffectCertainty.FAILED,
        EffectState.CONFIRMED: EffectCertainty.CONFIRMED,
        EffectState.UNKNOWN: EffectCertainty.UNKNOWN,
        EffectState.HUMAN_REVIEW: EffectCertainty.UNKNOWN,
    }
)


def _may_have_executed(history: Iterable[EffectState]) -> bool:
    uncertain = False
    for state in history:
        if state is EffectState.FAILED:
            uncertain = False
        elif state not in PRE_DISPATCH_STATES and state is not EffectState.ABANDONED:
            uncertain = True
    return uncertain


def _settled_before_attempt(history: Sequence[EffectState]) -> EffectState | None:
    for state in reversed(history):
        if state not in PRE_DISPATCH_STATES:
            return state
    return None


def closing_path(history: Sequence[EffectState]) -> tuple[EffectState, ...]:
    if not history:
        return ()
    current = history[-1]
    # Why: after DISPATCHED nobody knows whether the call left; closing it as not executed
    # would let a retry run it twice.
    if current is EffectState.DISPATCHED:
        return (EffectState.UNKNOWN,)
    if current not in PRE_DISPATCH_STATES:
        return ()
    before = _settled_before_attempt(history)
    # Why: a retry of an uncertain effect keeps its doubt; ABANDONED would read as never run.
    if before in UNCERTAIN_STATES:
        return (EffectState.DISPATCHED, EffectState.UNKNOWN)
    if before is EffectState.FAILED:
        return (EffectState.DISPATCHED, EffectState.FAILED)
    return (EffectState.ABANDONED,)


def restartable(history: Sequence[EffectState]) -> bool:
    return (
        bool(history)
        and history[-1] is EffectState.ABANDONED
        and EffectState.DISPATCHED not in history
    )


def certainty_of(history: Sequence[EffectState]) -> EffectCertainty:
    if not history:
        return EffectCertainty.NOT_EXECUTED
    current = history[-1]
    if current is EffectState.CONFIRMED:
        return EffectCertainty.CONFIRMED
    if current is EffectState.FAILED:
        return EffectCertainty.FAILED
    if current is EffectState.ABANDONED:
        if EffectState.DISPATCHED not in history:
            return EffectCertainty.NOT_EXECUTED
        return (
            EffectCertainty.UNKNOWN if _may_have_executed(history[:-1]) else EffectCertainty.FAILED
        )
    if current is EffectState.INTENT_RECORDED or current is EffectState.AUTHORIZED:
        if _settled_before_attempt(history) in UNCERTAIN_STATES:
            return EffectCertainty.UNKNOWN
        return EffectCertainty.IN_PROGRESS
    if (
        current is EffectState.DISPATCHED
        or current is EffectState.UNKNOWN
        or current is EffectState.HUMAN_REVIEW
    ):
        return EffectCertainty.UNKNOWN
    assert_never(current)


def certainty_of_state(state: EffectState) -> EffectCertainty:
    """What every history ending in ``state`` agrees on; UNKNOWN where earlier states decide."""
    return STATE_CERTAINTY[state]


__all__ = [
    "EffectCertainty",
    "EffectState",
    "LEGAL_TRANSITIONS",
    "LookupResult",
    "PRE_DISPATCH_STATES",
    "RecoveryMode",
    "UNFINISHED_STATES",
    "certainty_of",
    "certainty_of_state",
]
