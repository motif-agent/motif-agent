import asyncio
import itertools
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent._internal.runtime.runs.run_identity import ExternalRunId, OpenRuns, RunSequence
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.effects.errors import (
    DefinitelyNotExecuted,
    IllegalTransition,
    JournalUnavailable,
    RetryNotSafe,
)
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL

S = EffectState
ROUTE = (OperationKind.TOOL_CALL, "pay", "charge")
PAYLOAD = {"order": "o-1"}
SEQUENCE = RunSequence()
COUNTER = itertools.count(1)


class Flaky(InMemoryJournal):
    def __init__(self) -> None:
        super().__init__()
        self.fail_on: set[EffectState] = set()

    def begin(self, effect_id: str, meta: Any) -> None:
        if S.INTENT_RECORDED in self.fail_on:
            raise OSError("journal down writing intent_recorded")
        super().begin(effect_id, meta)

    def append(self, effect_id: str, state: EffectState) -> None:
        if state in self.fail_on:
            raise OSError(f"journal down writing {state.value}")
        super().append(effect_id, state)


class Remote:
    def __init__(self, *behaviours: str) -> None:
        self.behaviours = list(behaviours)
        self.keys: list[str] = []
        self.applied: list[str] = []

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        self.keys.append(operation.effect_id or "")
        behaviour = self.behaviours.pop(0) if self.behaviours else "applied"
        if behaviour == "refused":
            raise DefinitelyNotExecuted("refused before applying")
        self.applied.append(operation.effect_id or "")
        if behaviour == "lost":
            raise ConnectionError("response lost after applying")
        return b"{}"


def _clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC)


def managed(journal: InMemoryJournal, remote: Any) -> tuple[ManagedEffect, str]:
    runs = OpenRuns()
    kernel = Kernel(
        adapters={ROUTE: remote},
        rules=[],
        clock=_clock,
        permit_ttl=timedelta(seconds=30),
        open_runs=runs,
    )
    issued = SEQUENCE.allocate(ExternalRunId(_clock(), f"recovery-{next(COUNTER)}"))
    runs.admit(issued, max_open=10, max_suspended=10)
    return ManagedEffect(kernel, journal, {ROUTE: RecoveryMode.IDEMPOTENT_KEY}), issued.key


def operation(run_key: str) -> Operation:
    return Operation(
        kind=ROUTE[0],
        principal=DEFAULT_PRINCIPAL,
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=snapshot_of(PAYLOAD).digest,
        run_id=run_key,
        operation_id=f"op-{next(COUNTER)}",
    )


async def test_dx001_a_retry_whose_dispatch_write_failed_is_recovered_as_unknown() -> None:
    journal = Flaky()
    remote = Remote("lost")
    effects, key = managed(journal, remote)
    first = await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert first.state is S.UNKNOWN
    journal.fail_on = {S.DISPATCHED}
    with pytest.raises(JournalUnavailable):
        await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = set()
    assert await effects.arecover() == {"e1": S.UNKNOWN}
    assert journal.state_of("e1") is S.UNKNOWN
    assert S.ABANDONED not in journal.history("e1")
    assert remote.keys == ["e1"]


async def test_dx001_arecover_closes_the_interrupted_retry_as_unknown_too() -> None:
    journal = Flaky()
    effects, key = managed(journal, Remote("lost"))
    await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = {S.DISPATCHED}
    with pytest.raises(JournalUnavailable):
        await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = set()
    assert await effects.arecover() == {"e1": S.UNKNOWN}


async def test_dx001_the_same_id_is_never_run_again_after_the_recovered_retry() -> None:
    journal = Flaky()
    remote = Remote("lost")
    effects, key = managed(journal, remote)
    await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = {S.DISPATCHED}
    with pytest.raises(JournalUnavailable):
        await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = set()
    await effects.arecover()
    with pytest.raises(IllegalTransition, match="already has a record in state unknown"):
        await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert remote.applied == ["e1"]
    assert journal.state_of("e1#1") is None


async def test_dx020_a_refusal_on_a_retry_after_unknown_does_not_claim_failure() -> None:
    journal = Flaky()
    remote = Remote("lost", "refused")
    effects, key = managed(journal, remote)
    await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    outcome = await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert outcome.state is S.UNKNOWN
    assert journal.state_of("e1") is S.UNKNOWN
    assert remote.applied == ["e1"]


async def test_dx020_a_first_attempt_refusal_is_still_definitely_failed() -> None:
    journal = Flaky()
    effects, key = managed(journal, Remote("refused"))
    outcome = await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert outcome.state is S.FAILED
    retried = await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert retried.state is S.CONFIRMED


@pytest.mark.parametrize("failing", [S.AUTHORIZED, S.DISPATCHED])
async def test_dx005_a_journal_failure_before_dispatch_can_be_retried_under_the_same_id(
    failing: EffectState,
) -> None:
    journal = Flaky()
    remote = Remote()
    effects, key = managed(journal, remote)
    journal.fail_on = {failing}
    with pytest.raises(JournalUnavailable):
        await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = set()
    assert remote.keys == []
    outcome = await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert outcome.state is S.CONFIRMED
    assert len(remote.applied) == 1


@pytest.mark.parametrize("failing", [S.AUTHORIZED, S.DISPATCHED])
async def test_dx005_after_recovery_an_abandoned_effect_can_be_retried(
    failing: EffectState,
) -> None:
    journal = Flaky()
    remote = Remote()
    effects, key = managed(journal, remote)
    journal.fail_on = {failing}
    with pytest.raises(JournalUnavailable):
        await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.fail_on = set()
    assert await effects.arecover() == {"e1": S.ABANDONED}
    outcome = await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert outcome.state is S.CONFIRMED
    assert len(remote.applied) == 1
    with pytest.raises(IllegalTransition, match="later generation .e1#1. in state confirmed"):
        await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert len(remote.applied) == 1


async def test_a_pending_record_held_by_a_running_call_is_never_taken_over() -> None:
    journal = Flaky()
    gate = asyncio.Event()
    entered = asyncio.Event()
    calls: list[str] = []

    async def slow(content: bytes, op: Operation) -> bytes:
        calls.append(op.effect_id or "")
        entered.set()
        await gate.wait()
        return b"{}"

    effects, key = managed(journal, slow)
    running = asyncio.create_task(effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1"))
    await asyncio.wait_for(entered.wait(), 5)
    with pytest.raises(IllegalTransition, match="already has a record"):
        await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert await effects.arecover() == {}
    gate.set()
    assert (await running).state is S.CONFIRMED
    assert calls == ["e1"]


async def test_a_second_manager_on_the_same_journal_does_not_recover_a_running_call() -> None:
    journal = Flaky()
    gate = asyncio.Event()
    entered = asyncio.Event()

    async def slow(content: bytes, op: Operation) -> bytes:
        entered.set()
        await gate.wait()
        return b"{}"

    effects, key = managed(journal, slow)
    other, _ = managed(journal, Remote())
    running = asyncio.create_task(effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1"))
    await asyncio.wait_for(entered.wait(), 5)
    assert await other.arecover() == {}
    gate.set()
    assert (await running).state is S.CONFIRMED


async def test_a_retry_of_an_effect_with_no_record_is_refused_as_unsafe() -> None:
    effects, key = managed(InMemoryJournal(), Remote())
    with pytest.raises(RetryNotSafe, match="'missing' has no record to retry"):
        await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="missing")
