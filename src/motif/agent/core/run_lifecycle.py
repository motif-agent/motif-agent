from dataclasses import dataclass, replace
from enum import StrEnum


class RunPhase(StrEnum):
    ACTIVE = "active"
    CLOSING = "closing"
    SUSPENDED = "suspended"
    RECOVERY = "recovery"
    CLOSED = "closed"


class RunEvent(StrEnum):
    ACQUIRE = "acquire"
    RELEASE = "release"
    CLOSE = "close"
    END_RECORDED = "end_recorded"
    END_NOT_RECORDED = "end_not_recorded"
    RESUME = "resume"
    RECOVERED = "recovered"
    ABANDON = "abandon"


class Operation(StrEnum):
    MODEL_CALL = "model_call"
    NEW_EFFECT = "new_effect"
    ISSUE_RECEIPT = "issue_receipt"
    COMPLETE_IN_FLIGHT = "complete_in_flight"
    RESUME = "resume"
    RECOVER = "recover"


@dataclass(frozen=True)
class RunSnapshot:
    phase: RunPhase
    leases: int


ALLOWED_OPERATIONS: dict[RunPhase, frozenset[Operation]] = {
    RunPhase.ACTIVE: frozenset(Operation),
    RunPhase.CLOSING: frozenset({Operation.COMPLETE_IN_FLIGHT}),
    RunPhase.SUSPENDED: frozenset({Operation.RESUME}),
    RunPhase.RECOVERY: frozenset({Operation.RECOVER, Operation.COMPLETE_IN_FLIGHT}),
    RunPhase.CLOSED: frozenset(),
}


def initial() -> RunSnapshot:
    return RunSnapshot(RunPhase.ACTIVE, 0)


def _acquire(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is not RunPhase.ACTIVE:
        return snapshot
    return replace(snapshot, leases=snapshot.leases + 1)


def _release(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.leases == 0:
        return snapshot
    return replace(snapshot, leases=snapshot.leases - 1)


def _close(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is not RunPhase.ACTIVE:
        return snapshot
    return replace(snapshot, phase=RunPhase.CLOSING)


def _end_recorded(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is RunPhase.CLOSING and snapshot.leases == 0:
        return RunSnapshot(RunPhase.CLOSED, 0)
    return snapshot


def _end_not_recorded(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is RunPhase.CLOSING and snapshot.leases == 0:
        return RunSnapshot(RunPhase.SUSPENDED, 0)
    return snapshot


def _resume(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is RunPhase.SUSPENDED:
        return RunSnapshot(RunPhase.RECOVERY, 0)
    return snapshot


def _recovered(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is RunPhase.RECOVERY:
        return RunSnapshot(RunPhase.ACTIVE, 0)
    return snapshot


def _abandon(snapshot: RunSnapshot) -> RunSnapshot:
    if snapshot.phase is RunPhase.SUSPENDED:
        return RunSnapshot(RunPhase.CLOSED, 0)
    return snapshot


TRANSITIONS = {
    RunEvent.ACQUIRE: _acquire,
    RunEvent.RELEASE: _release,
    RunEvent.CLOSE: _close,
    RunEvent.END_RECORDED: _end_recorded,
    RunEvent.END_NOT_RECORDED: _end_not_recorded,
    RunEvent.RESUME: _resume,
    RunEvent.RECOVERED: _recovered,
    RunEvent.ABANDON: _abandon,
}


def apply(snapshot: RunSnapshot, event: RunEvent) -> RunSnapshot:
    return TRANSITIONS[event](snapshot)
