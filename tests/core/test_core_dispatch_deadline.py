import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent._internal.runtime.runs.run_identity import ExternalRunId, OpenRuns, RunSequence
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.effects.errors import RetryNotSafe
from tystio.agent.kernel.effects.state import EffectState, LookupResult, RecoveryMode
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.sdk.execution.development import VirtualClock
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from waiting import park

ROUTE = (OperationKind.TOOL_CALL, "pay", "charge")
PAYLOAD = {"order": "o1"}
SEQUENCE = RunSequence()


class DeadlineJournal(InMemoryJournal):
    def __init__(self, limit: float, *, settled: bool = True, slow_dispatch: float = 0) -> None:
        super().__init__()
        self.max_dispatch_seconds = limit
        self.settled = settled
        self.slow_dispatch = slow_dispatch

    def append(self, effect_id: str, state: EffectState) -> None:
        if state is EffectState.DISPATCHED and self.slow_dispatch:
            time.sleep(self.slow_dispatch)
        super().append(effect_id, state)

    def dispatch_settled(self, effect_id: str) -> bool:
        return self.settled


def managed(
    journal: InMemoryJournal, adapter: Any, mode: RecoveryMode
) -> tuple[ManagedEffect, str]:
    runs = OpenRuns()
    kernel = Kernel(
        adapters={ROUTE: adapter},
        rules=[],
        clock=VirtualClock(),
        permit_ttl=timedelta(seconds=30),
        open_runs=runs,
    )
    issued = SEQUENCE.allocate(ExternalRunId(datetime(2026, 1, 1, tzinfo=UTC), "run-1"))
    runs.admit(issued, max_open=10, max_suspended=10)
    return ManagedEffect(kernel, journal, {ROUTE: mode}), issued.key


def operation(run_key: str) -> Operation:
    return Operation(
        kind=ROUTE[0],
        principal=DEFAULT_PRINCIPAL,
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=snapshot_of(PAYLOAD).digest,
        run_id=run_key,
        operation_id=f"op-{run_key}",
    )


async def run(effects: ManagedEffect, key: str) -> EffectState:
    outcome = await effects.run(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    return outcome.state


async def test_a_call_that_outlives_the_dispatch_limit_ends_unknown() -> None:
    finished: list[str] = []

    async def slow(content: bytes, op: Operation) -> bytes:
        await park()
        finished.append("late")
        return b"{}"

    effects, key = managed(DeadlineJournal(0.1), slow, RecoveryMode.NONE)
    started = time.monotonic()
    assert await run(effects, key) is EffectState.UNKNOWN
    assert time.monotonic() - started < 2
    assert finished == []


async def test_a_dispatch_whose_deadline_passed_while_recording_is_never_sent() -> None:
    sent: list[bytes] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        sent.append(content)
        return b"{}"

    journal = DeadlineJournal(0.05, slow_dispatch=0.1)
    effects, key = managed(journal, adapter, RecoveryMode.NONE)
    assert await run(effects, key) is EffectState.FAILED
    assert sent == []


async def test_the_adapter_sees_the_effect_id_to_use_as_an_idempotency_key() -> None:
    seen: list[str] = []

    async def adapter(content: bytes, op: Operation) -> bytes:
        seen.append(op.effect_id)
        return b"{}"

    effects, key = managed(DeadlineJournal(5), adapter, RecoveryMode.NONE)
    assert await run(effects, key) is EffectState.CONFIRMED
    assert seen == ["e1"]


async def lost(content: bytes, op: Operation) -> bytes:
    raise ConnectionError("response lost")


async def not_applied(effect_id: str) -> LookupResult:
    return LookupResult.NOT_APPLIED


async def test_an_unknown_effect_is_retried_only_after_its_dispatch_deadline() -> None:
    journal = DeadlineJournal(5, settled=False)
    effects, key = managed(journal, lost, RecoveryMode.IDEMPOTENT_KEY)
    assert await run(effects, key) is EffectState.UNKNOWN
    with pytest.raises(RetryNotSafe, match="dispatch deadline"):
        await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.settled = True
    outcome = await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    assert outcome.state is EffectState.UNKNOWN


async def test_a_lookup_that_finds_nothing_settles_only_after_the_dispatch_deadline() -> None:
    journal = DeadlineJournal(5, settled=False)
    effects, key = managed(journal, lost, RecoveryMode.STATUS_LOOKUP)
    assert await run(effects, key) is EffectState.UNKNOWN
    assert await effects.reconcile("e1", not_applied) is EffectState.UNKNOWN
    assert journal.state_of("e1") is EffectState.UNKNOWN
    journal.settled = True
    assert await effects.reconcile("e1", not_applied) is EffectState.FAILED


async def test_a_plain_string_lookup_answer_still_waits_for_the_dispatch_deadline() -> None:
    async def plain(effect_id: str) -> LookupResult:
        return "not_applied"  # type: ignore[return-value]

    journal = DeadlineJournal(5, settled=False)
    effects, key = managed(journal, lost, RecoveryMode.STATUS_LOOKUP)
    assert await run(effects, key) is EffectState.UNKNOWN
    assert await effects.reconcile("e1", plain) is EffectState.UNKNOWN
    with pytest.raises(RetryNotSafe, match="not safe to retry"):
        await effects.retry(operation(key), snapshot_of(PAYLOAD), effect_id="e1")
    journal.settled = True
    assert await effects.reconcile("e1", plain) is EffectState.FAILED


@pytest.mark.parametrize("answer", ["applied?", None, 1, ["applied"]])
async def test_a_lookup_answer_that_is_not_a_lookup_result_leaves_the_effect_unknown(
    answer: object,
) -> None:
    async def odd(effect_id: str) -> LookupResult:
        return answer  # type: ignore[return-value]

    journal = DeadlineJournal(5)
    effects, key = managed(journal, lost, RecoveryMode.STATUS_LOOKUP)
    assert await run(effects, key) is EffectState.UNKNOWN
    assert await effects.reconcile("e1", odd) is EffectState.UNKNOWN
    assert journal.state_of("e1") is EffectState.UNKNOWN


def test_a_journal_must_declare_a_positive_dispatch_limit() -> None:
    with pytest.raises(ValueError, match="max_dispatch_seconds"):
        managed(DeadlineJournal(0), None, RecoveryMode.NONE)
