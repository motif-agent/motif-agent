"""Shared contract every EffectJournal backend must satisfy (INV-EFFECT-01..07).

A backend opts in by subclassing ``JournalContract`` in a test module and providing a
``harness`` fixture that returns a ``JournalHarness`` for a fresh, empty journal:

    class TestMyJournal(JournalContract):
        @pytest.fixture
        def harness(self, tmp_path: Path) -> Iterator[JournalHarness]:
            journal = MyJournal(...)
            yield JournalHarness(journal, expire=lambda: None)
            journal.close()

``expire`` must make every lease and dispatch deadline of the journal lapse (a no-op for
journals without leases), so recovery can see the records the test left unfinished.
The module depends only on ``motif.agent.core`` and pytest, so a third-party journal package can
copy it or import it from a motif-agent checkout.
"""

import asyncio
import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

import pytest

from motif.agent.core.digest import snapshot_of
from motif.agent.core.effects import (
    LEGAL_TRANSITIONS,
    DefinitelyNotExecuted,
    EffectCertainty,
    EffectJournal,
    EffectMeta,
    EffectOutcome,
    EffectRecordExists,
    EffectState,
    IllegalTransition,
    JournalUnavailable,
    LookupResult,
    ManagedEffect,
    RecoveryMode,
    certainty_of,
)
from motif.agent.core.mediation.kernel import Kernel, Operation, OperationKind
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.core.runs.run_identity import ExternalRunId, OpenRuns, RunSequence

S = EffectState
ROUTE = (OperationKind.TOOL_CALL, "pay", "charge")
PAYLOAD = {"order": "o-1"}
META = EffectMeta(ROUTE, snapshot_of(PAYLOAD).digest, RecoveryMode.IDEMPOTENT_KEY)
PRINCIPAL = PrincipalContext(
    requester=PrincipalRef("user", "contract-user"),
    actor=PrincipalRef("agent", "contract-agent"),
    service=PrincipalRef("service", "contract-service"),
    tenant_id="contract-tenant",
)
_SEQUENCE = RunSequence()
_RUNS = itertools.count(1)


def _fixed_clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class JournalHarness:
    journal: EffectJournal
    expire: Callable[[], None]

    @property
    def process_local(self) -> bool:
        return getattr(self.journal, "process_local", False) is True


class InjectedFault(Exception): ...


class FaultyJournal:
    """Delegates to a real journal and fails chosen writes once, before they reach it."""

    def __init__(self, inner: EffectJournal) -> None:
        self.inner = inner
        self.process_local = getattr(inner, "process_local", False) is True
        self.armed: list[EffectState] = []

    def arm(self, *states: EffectState) -> None:
        self.armed.extend(states)

    def _fault(self, state: EffectState) -> None:
        if state in self.armed:
            self.armed.remove(state)
            raise InjectedFault(f"journal down writing {state.value}")

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        self._fault(S.INTENT_RECORDED)
        self.inner.begin(effect_id, meta)

    def append(self, effect_id: str, state: EffectState) -> None:
        self._fault(state)
        self.inner.append(effect_id, state)

    def state_of(self, effect_id: str) -> EffectState | None:
        return self.inner.state_of(effect_id)

    def meta_of(self, effect_id: str) -> EffectMeta:
        return self.inner.meta_of(effect_id)

    def history(self, effect_id: str) -> tuple[EffectState, ...]:
        return self.inner.history(effect_id)

    def unfinished(self) -> tuple[str, ...]:
        return self.inner.unfinished()


class Behaviour(StrEnum):
    APPLIED = "applied"
    LOST = "lost"
    NOT_EXECUTED = "not_executed"


@dataclass
class Remote:
    """A fake remote side that deduplicates by idempotency key, as a payment API would."""

    behaviours: list[Behaviour] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    applied: set[str] = field(default_factory=set)
    gate: asyncio.Event | None = None
    entered: asyncio.Event = field(default_factory=asyncio.Event)

    async def __call__(self, content: bytes, operation: Operation) -> bytes:
        key = operation.effect_id or ""
        self.calls.append(key)
        self.entered.set()
        if self.gate is not None:
            await self.gate.wait()
        behaviour = self.behaviours.pop(0) if self.behaviours else Behaviour.APPLIED
        if behaviour is Behaviour.NOT_EXECUTED:
            raise DefinitelyNotExecuted("refused before applying")
        self.applied.add(key)
        if behaviour is Behaviour.LOST:
            raise ConnectionError("response lost after applying")
        return b'{"ok": true}'


@dataclass
class Rig:
    effects: ManagedEffect
    journal: FaultyJournal
    remote: Remote
    run_key: str

    def operation(self) -> Operation:
        return Operation(
            kind=ROUTE[0],
            principal=PRINCIPAL,
            resource=ROUTE[1],
            action=ROUTE[2],
            payload_digest=snapshot_of(PAYLOAD).digest,
            run_id=self.run_key,
            operation_id=f"op-{next(_RUNS)}",
        )

    async def run(self, effect_id: str = "e1") -> EffectOutcome:
        return await self.effects.run(self.operation(), snapshot_of(PAYLOAD), effect_id=effect_id)

    async def retry(self, effect_id: str = "e1") -> EffectOutcome:
        return await self.effects.retry(self.operation(), snapshot_of(PAYLOAD), effect_id=effect_id)


def rig(journal: EffectJournal, mode: RecoveryMode = RecoveryMode.IDEMPOTENT_KEY) -> Rig:
    remote = Remote()
    runs = OpenRuns()
    kernel = Kernel(
        adapters={ROUTE: remote},
        rules=[],
        clock=_fixed_clock,
        permit_ttl=timedelta(seconds=30),
        open_runs=runs,
    )
    issued = _SEQUENCE.allocate(
        ExternalRunId(datetime(2026, 1, 1, tzinfo=UTC), f"contract-{next(_RUNS)}")
    )
    runs.admit(issued, max_open=10, max_suspended=10)
    faulty = FaultyJournal(journal)
    return Rig(ManagedEffect(kernel, faulty, {ROUTE: mode}), faulty, remote, issued.key)


def recorded(journal: EffectJournal, effect_id: str, *states: EffectState) -> None:
    journal.begin(effect_id, META)
    for state in states:
        journal.append(effect_id, state)


def has_trustworthy_evidence(history: Sequence[EffectState], refusals: Sequence[bool]) -> bool:
    """FAILED is trustworthy only when the attempt that wrote it had no unresolved earlier one.

    ``refusals`` lists, per dispatched attempt, whether the adapter refused before applying.
    A DISPATCHED beyond that list was written by recovery for an attempt that never reached the
    adapter, so it carries the evidence of the record before it.
    """
    attempt = -1
    uncertain = False
    for index, state in enumerate(history):
        if state is S.DISPATCHED:
            attempt += 1
        elif state is S.FAILED:
            refused = refusals[attempt] if attempt < len(refusals) else not uncertain
            if history[index - 1] is S.DISPATCHED and (uncertain or not refused):
                return False
            uncertain = False
        elif state in (S.UNKNOWN, S.HUMAN_REVIEW):
            uncertain = True
    return True


FAULT_POINTS = (None, S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED, "settle")
SETTLE_STATES = (S.CONFIRMED, S.FAILED, S.UNKNOWN)
PHASES = ("first", "after_unknown", "after_failed")


def _cases() -> list[tuple[str, Behaviour, Any, bool]]:
    cases = []
    for phase, behaviour, fault, sync in itertools.product(
        PHASES, Behaviour, FAULT_POINTS, (True, False)
    ):
        if phase != "first" and fault is S.INTENT_RECORDED:
            continue
        cases.append((phase, behaviour, fault, sync))
    return cases


def _expected_final(
    phase: str, behaviour: Behaviour, fault: Any
) -> tuple[EffectState | None, bool]:
    """The state after recovery, and whether the adapter is called in the faulted attempt."""
    prior = {"first": None, "after_unknown": S.UNKNOWN, "after_failed": S.FAILED}[phase]
    if fault is S.INTENT_RECORDED:
        return None, False
    if fault in (S.AUTHORIZED, S.DISPATCHED):
        if prior is None:
            return S.ABANDONED, False
        return prior, False
    if fault == "settle":
        return S.UNKNOWN, True
    if behaviour is Behaviour.APPLIED:
        return S.CONFIRMED, True
    if behaviour is Behaviour.LOST:
        return S.UNKNOWN, True
    return (S.UNKNOWN if prior is S.UNKNOWN else S.FAILED), True


class JournalContract:
    """Subclass and provide a ``harness`` fixture; see the module docstring."""

    # Transition rules (INV-EFFECT-07)

    def test_begin_records_the_intent_and_a_second_begin_is_refused(
        self, harness: JournalHarness
    ) -> None:
        journal = harness.journal
        journal.begin("t1", META)
        assert journal.state_of("t1") is S.INTENT_RECORDED
        assert journal.history("t1") == (S.INTENT_RECORDED,)
        assert journal.meta_of("t1") == META
        with pytest.raises(IllegalTransition, match="already has a record"):
            journal.begin("t1", META)
        assert journal.state_of("missing") is None

    @pytest.mark.parametrize(
        "source", [state for state in S if state is not S.INTENT_RECORDED], ids=str
    )
    def test_only_legal_transitions_are_accepted(
        self, harness: JournalHarness, source: EffectState
    ) -> None:
        paths = {
            S.AUTHORIZED: (S.AUTHORIZED,),
            S.DISPATCHED: (S.AUTHORIZED, S.DISPATCHED),
            S.CONFIRMED: (S.AUTHORIZED, S.DISPATCHED, S.CONFIRMED),
            S.FAILED: (S.AUTHORIZED, S.DISPATCHED, S.FAILED),
            S.UNKNOWN: (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN),
            S.HUMAN_REVIEW: (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN, S.HUMAN_REVIEW),
            S.ABANDONED: (S.ABANDONED,),
        }
        journal = harness.journal
        for target in S:
            effect_id = f"t-{source.value}-{target.value}"
            recorded(journal, effect_id, *paths[source])
            if target in LEGAL_TRANSITIONS[source]:
                journal.append(effect_id, target)
                assert journal.state_of(effect_id) is target
            else:
                with pytest.raises(IllegalTransition):
                    journal.append(effect_id, target)
                assert journal.state_of(effect_id) is source

    def test_unfinished_lists_exactly_the_open_records(self, harness: JournalHarness) -> None:
        journal = harness.journal
        recorded(journal, "u-intent")
        recorded(journal, "u-auth", S.AUTHORIZED)
        recorded(journal, "u-sent", S.AUTHORIZED, S.DISPATCHED)
        recorded(journal, "u-done", S.AUTHORIZED, S.DISPATCHED, S.CONFIRMED)
        recorded(journal, "u-unknown", S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN)
        recorded(journal, "u-gone", S.ABANDONED)
        harness.expire()
        assert set(journal.unfinished()) == {"u-intent", "u-auth", "u-sent"}

    # Recovery decides from history (INV-EFFECT-01, root cause 1)

    @pytest.mark.parametrize("asynchronous", [False, True], ids=["recover", "arecover"])
    @pytest.mark.parametrize(
        ("prefix", "closed", "certainty"),
        [
            ((), S.ABANDONED, EffectCertainty.NOT_EXECUTED),
            ((S.AUTHORIZED,), S.ABANDONED, EffectCertainty.NOT_EXECUTED),
            ((S.AUTHORIZED, S.DISPATCHED), S.UNKNOWN, EffectCertainty.UNKNOWN),
            (
                (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN, S.AUTHORIZED),
                S.UNKNOWN,
                EffectCertainty.UNKNOWN,
            ),
            (
                (S.AUTHORIZED, S.DISPATCHED, S.FAILED, S.AUTHORIZED),
                S.FAILED,
                EffectCertainty.FAILED,
            ),
        ],
        ids=["intent", "authorized", "dispatched", "retry-after-unknown", "retry-after-failed"],
    )
    async def test_recovery_closes_an_open_record_from_its_history(
        self,
        harness: JournalHarness,
        asynchronous: bool,
        prefix: tuple[EffectState, ...],
        closed: EffectState,
        certainty: EffectCertainty,
    ) -> None:
        recorded(harness.journal, "r1", *prefix)
        harness.expire()
        effects = rig(harness.journal).effects
        recovered = await effects.arecover() if asynchronous else effects.recover()
        assert recovered == {"r1": closed}
        history = harness.journal.history("r1")
        assert history[: len(prefix) + 1] == (S.INTENT_RECORDED, *prefix)
        assert history[-1] is closed
        assert certainty_of(history) is certainty
        if S.DISPATCHED in prefix and S.FAILED not in prefix:
            assert closed not in (S.ABANDONED, S.FAILED)

    # Generations (INV-EFFECT-03): one rule for every caller

    async def test_an_effect_that_never_dispatched_starts_again_in_a_new_generation(
        self, harness: JournalHarness
    ) -> None:
        recorded(harness.journal, "g1", S.AUTHORIZED, S.ABANDONED)
        subject = rig(harness.journal)
        outcome = await subject.run("g1")
        assert outcome.state is S.CONFIRMED
        assert outcome.effect_id == "g1"
        assert subject.remote.calls == ["g1#1"]
        with pytest.raises(EffectRecordExists) as conflict:
            await subject.run("g1")
        assert conflict.value.journal_id == "g1#1"
        assert conflict.value.state is S.CONFIRMED
        assert conflict.value.certainty is EffectCertainty.CONFIRMED
        assert subject.remote.calls == ["g1#1"]

    @pytest.mark.parametrize(
        "prefix",
        [
            (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN),
            (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN, S.HUMAN_REVIEW),
            (S.AUTHORIZED, S.DISPATCHED, S.CONFIRMED),
            (S.AUTHORIZED, S.DISPATCHED, S.FAILED),
            (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN, S.AUTHORIZED, S.ABANDONED),
        ],
        ids=["unknown", "review", "confirmed", "failed", "legacy-abandoned-after-dispatch"],
    )
    async def test_an_effect_that_dispatched_never_starts_a_new_generation(
        self, harness: JournalHarness, prefix: tuple[EffectState, ...]
    ) -> None:
        journal = harness.journal
        recorded(journal, "d1", *prefix)
        subject = rig(journal)
        with pytest.raises(EffectRecordExists) as conflict:
            await subject.run("d1")
        assert conflict.value.state is prefix[-1]
        assert subject.remote.calls == []
        assert journal.state_of("d1#1") is None

    async def test_a_pending_record_left_by_a_journal_failure_is_retried_safely(
        self, harness: JournalHarness
    ) -> None:
        subject = rig(harness.journal)
        subject.journal.arm(S.AUTHORIZED)
        with pytest.raises(JournalUnavailable) as failure:
            await subject.run("p1")
        assert failure.value.effect_id == "p1"
        assert failure.value.certainty is EffectCertainty.NOT_EXECUTED
        assert failure.value.retry_safe
        assert subject.remote.calls == []
        if harness.process_local:
            outcome = await subject.run("p1")
        else:
            with pytest.raises(EffectRecordExists) as conflict:
                await subject.run("p1")
            assert conflict.value.certainty is EffectCertainty.IN_PROGRESS
            harness.expire()
            assert await subject.effects.arecover() == {"p1": S.ABANDONED}
            outcome = await subject.run("p1")
        assert outcome.state is S.CONFIRMED
        assert subject.remote.calls == ["p1#1"]
        assert harness.journal.history("p1")[-1] is S.ABANDONED

    # Concurrency: one effect id begun concurrently runs once

    async def test_the_same_effect_id_begun_concurrently_runs_once(
        self, harness: JournalHarness
    ) -> None:
        subject = rig(harness.journal)
        subject.remote.gate = asyncio.Event()
        first = asyncio.create_task(subject.run("c1"))
        await asyncio.wait_for(subject.remote.entered.wait(), 5)
        with pytest.raises(EffectRecordExists) as conflict:
            await subject.run("c1")
        assert conflict.value.state is S.DISPATCHED
        assert conflict.value.certainty is EffectCertainty.UNKNOWN
        subject.remote.gate.set()
        assert (await first).state is S.CONFIRMED
        assert subject.remote.calls == ["c1"]

    async def test_the_same_effect_id_raced_before_dispatch_runs_once(
        self, harness: JournalHarness
    ) -> None:
        subject = rig(harness.journal)
        subject.remote.gate = asyncio.Event()
        racers = [asyncio.create_task(subject.run("c2")) for _ in range(4)]
        await asyncio.wait_for(subject.remote.entered.wait(), 5)
        subject.remote.gate.set()
        results = await asyncio.gather(*racers, return_exceptions=True)
        outcomes = [result for result in results if isinstance(result, EffectOutcome)]
        conflicts = [result for result in results if isinstance(result, EffectRecordExists)]
        assert len(outcomes) == 1 and len(conflicts) == 3
        assert subject.remote.calls == ["c2"]

    # Retry never re-dispatches FAILED as FAILED on doubt (root cause 2)

    async def test_a_refusal_on_a_retry_after_unknown_stays_unknown(
        self, harness: JournalHarness
    ) -> None:
        subject = rig(harness.journal)
        subject.remote.behaviours = [Behaviour.LOST, Behaviour.NOT_EXECUTED]
        assert (await subject.run("x1")).state is S.UNKNOWN
        outcome = await subject.retry("x1")
        assert outcome.state is S.UNKNOWN
        assert isinstance(outcome.cause, DefinitelyNotExecuted)
        assert harness.journal.state_of("x1") is S.UNKNOWN
        assert subject.remote.calls == ["x1", "x1"]

    async def test_a_status_lookup_that_finds_nothing_is_trustworthy_evidence(
        self, harness: JournalHarness
    ) -> None:
        subject = rig(harness.journal, RecoveryMode.STATUS_LOOKUP)
        subject.remote.behaviours = [Behaviour.LOST]
        assert (await subject.run("l1")).state is S.UNKNOWN
        harness.expire()

        async def not_applied(effect_id: str) -> LookupResult:
            return LookupResult.NOT_APPLIED

        assert await subject.effects.reconcile("l1", not_applied) is S.FAILED
        assert certainty_of(harness.journal.history("l1")) is EffectCertainty.FAILED

    # Fault-injection matrix and property (INV-EFFECT-01..04, 06)

    @pytest.mark.parametrize(("phase", "behaviour", "fault", "sync"), _cases())
    async def test_fault_matrix(
        self,
        harness: JournalHarness,
        phase: str,
        behaviour: Behaviour,
        fault: Any,
        sync: bool,
    ) -> None:
        subject = rig(harness.journal)
        refusals: list[bool] = []
        if phase == "after_unknown":
            subject.remote.behaviours.append(Behaviour.LOST)
            assert (await subject.run()).state is S.UNKNOWN
            refusals.append(False)
        elif phase == "after_failed":
            subject.remote.behaviours.append(Behaviour.NOT_EXECUTED)
            assert (await subject.run()).state is S.FAILED
            refusals.append(True)
        harness.expire()
        calls_before = len(subject.remote.calls)
        subject.remote.behaviours.append(behaviour)
        if fault == "settle":
            subject.journal.arm(*SETTLE_STATES)
        elif fault is not None:
            subject.journal.arm(fault)
        attempt = subject.run if phase == "first" else subject.retry
        expected, dispatches = _expected_final(phase, behaviour, fault)
        outcome: EffectOutcome | None = None
        try:
            outcome = await attempt()
        except JournalUnavailable as failure:
            assert fault in (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED)
            want = {
                "first": EffectCertainty.NOT_EXECUTED,
                "after_unknown": EffectCertainty.UNKNOWN,
                "after_failed": EffectCertainty.FAILED,
            }[phase]
            assert failure.certainty is want
            assert failure.retry_safe is (want is EffectCertainty.NOT_EXECUTED)
        subject.journal.armed.clear()
        if dispatches:
            refusals.append(behaviour is Behaviour.NOT_EXECUTED)
        calls = subject.remote.calls[calls_before:]
        assert len(calls) == (1 if dispatches else 0)
        assert set(subject.remote.calls) <= {"e1"}, "the idempotency key never changes"
        if outcome is not None:
            assert outcome.effect_id == "e1"
            if fault == "settle":
                assert outcome.state is S.UNKNOWN
                assert isinstance(outcome.cause, InjectedFault)
            else:
                assert outcome.state is expected
            if behaviour is not Behaviour.APPLIED and fault != "settle":
                assert outcome.cause is not None
        harness.expire()
        effects = subject.effects
        if sync:
            effects.recover()
        else:
            await effects.arecover()
        if expected is None:
            assert harness.journal.state_of("e1") is None
            history: tuple[EffectState, ...] = ()
        else:
            history = harness.journal.history("e1")
            assert history[-1] is expected
        # property: doubt is never closed without trustworthy evidence
        if subject.remote.applied:
            assert history[-1] not in (S.ABANDONED, S.FAILED)
        if S.DISPATCHED in history and history[-1] in (S.ABANDONED, S.FAILED):
            assert has_trustworthy_evidence(history, refusals), history
        # a later attempt under the same id runs only when nothing may have executed
        certainty = certainty_of(history)
        before = len(subject.remote.calls)
        try:
            await subject.run()
        except EffectRecordExists as conflict:
            assert certainty is not EffectCertainty.NOT_EXECUTED
            assert conflict.certainty is certainty
            assert len(subject.remote.calls) == before
        else:
            assert certainty is EffectCertainty.NOT_EXECUTED
            assert len(subject.remote.calls) == before + 1
            assert subject.remote.calls[-1] == ("e1" if expected is None else "e1#1")
        assert len(subject.remote.applied - {"e1#1"}) <= 1
