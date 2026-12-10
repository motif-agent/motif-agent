import asyncio
import itertools
from collections import Counter
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    invariant,
    precondition,
    rule,
)

from hypothesis_support import run_machine
from journal_contract import SETTLE_STATES, Behaviour, Remote, rig
from motif.agent.core.effects.errors import EffectRecordExists, JournalUnavailable, RetryNotSafe
from motif.agent.core.effects.journal import EffectJournal
from motif.agent.core.effects.memory import InMemoryJournal
from motif.agent.core.effects.outcome import EffectOutcome
from motif.agent.core.effects.state import LEGAL_TRANSITIONS, EffectState, RecoveryMode
from motif.agent.ext.storage.journal import FileEffectJournal

S = EffectState
BASES = ("e1", "e2")
FAULTS = (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED, "settle")
FAULT = st.none() | st.none() | st.sampled_from(FAULTS)
PRE_DISPATCH = frozenset({S.INTENT_RECORDED, S.AUTHORIZED})
UNFINISHED = PRE_DISPATCH | {S.DISPATCHED}
UNCERTAIN = frozenset({S.UNKNOWN, S.HUMAN_REVIEW})
EXECUTING = frozenset({Behaviour.APPLIED, Behaviour.LOST})
_LOGS = itertools.count(1)


class Expected(Exception):
    """What the model says a call raises; carried out of the planning step."""

    def __init__(self, kind: type[Exception], state: EffectState | None = None) -> None:
        super().__init__(kind.__name__)
        self.kind = kind
        self.state = state


def generation(base: str, number: int) -> str:
    return base if number == 0 else f"{base}#{number}"


def closing_path(history: list[EffectState]) -> list[EffectState]:
    """How recovery closes an open record, read from the history independently of core."""
    if history[-1] is S.DISPATCHED:
        return [S.UNKNOWN]
    settled = next((state for state in reversed(history) if state not in PRE_DISPATCH), None)
    if settled in UNCERTAIN:
        return [S.DISPATCHED, S.UNKNOWN]
    if settled is S.FAILED:
        return [S.DISPATCHED, S.FAILED]
    return [S.ABANDONED]


class ManagedEffectMachine(RuleBasedStateMachine):
    """Runs, retries, crashes and races effects against a fake tool; the model predicts each."""

    def __init__(self, directory: Path | None, mode: RecoveryMode) -> None:
        super().__init__()
        self.loop = asyncio.new_event_loop()
        self.path = None if directory is None else directory / f"effects-{next(_LOGS)}.log"
        self.journal: EffectJournal = (
            InMemoryJournal() if self.path is None else FileEffectJournal(self.path)
        )
        self.mode = mode
        self.remote = Remote()
        self.subject = rig(self.journal, mode, self.remote)
        self.model: dict[str, list[EffectState]] = {}
        self.calls: Counter[str] = Counter()
        self.executions: Counter[str] = Counter()

    def teardown(self) -> None:
        if isinstance(self.journal, FileEffectJournal):
            self.journal.close()
        self.loop.close()

    def latest(self, base: str) -> str:
        number = 0
        while generation(base, number + 1) in self.model:
            number += 1
        return generation(base, number)

    def plan_run(self, base: str, fault: object) -> str:
        """The journal id a run dispatches under, recording the model's intent and abandon."""
        if fault is S.INTENT_RECORDED:
            raise Expected(JournalUnavailable)
        if base in self.model:
            slot = self.latest(base)
            history = self.model[slot]
            never_dispatched = S.DISPATCHED not in history
            if not never_dispatched or history[-1] not in PRE_DISPATCH | {S.ABANDONED}:
                raise Expected(EffectRecordExists, history[-1])
            if history[-1] is not S.ABANDONED:
                history.append(S.ABANDONED)
            journal_id = generation(base, int(slot.partition("#")[2] or 0) + 1)
        else:
            journal_id = base
        self.model[journal_id] = [S.INTENT_RECORDED]
        return journal_id

    def plan_attempt(
        self, journal_id: str, prior: EffectState | None, behaviour: Behaviour, fault: object
    ) -> EffectState:
        history = self.model[journal_id]
        if fault is S.AUTHORIZED:
            raise Expected(JournalUnavailable)
        history.append(S.AUTHORIZED)
        if fault is S.DISPATCHED:
            raise Expected(JournalUnavailable)
        history.append(S.DISPATCHED)
        if fault == "settle":
            return S.UNKNOWN
        settled = {
            Behaviour.APPLIED: S.CONFIRMED,
            Behaviour.LOST: S.UNKNOWN,
            Behaviour.NOT_EXECUTED: S.UNKNOWN if prior in UNCERTAIN else S.FAILED,
        }[behaviour]
        history.append(settled)
        return settled

    def perform(
        self,
        call: Coroutine[Any, Any, Any],
        behaviour: Behaviour,
        fault: object,
        expected: Expected | None,
    ) -> Any:
        self.remote.behaviours = [behaviour]
        if fault == "settle":
            self.subject.journal.arm(*SETTLE_STATES)
        elif isinstance(fault, EffectState):
            self.subject.journal.arm(fault)
        before = len(self.remote.calls)
        try:
            if expected is None:
                return self.loop.run_until_complete(call)
            with pytest.raises(expected.kind) as raised:
                self.loop.run_until_complete(call)
            if expected.state is not None:
                assert getattr(raised.value, "state", None) is expected.state
            return None
        finally:
            self.subject.journal.armed.clear()
            self.remote.behaviours.clear()
            for key in self.remote.calls[before:]:
                self.calls[key] += 1
                self.executions[key] += behaviour in EXECUTING

    @rule(
        base=st.sampled_from(BASES),
        behaviour=st.sampled_from(Behaviour),
        fault=FAULT,
    )
    def run(self, base: str, behaviour: Behaviour, fault: object) -> None:
        try:
            journal_id = self.plan_run(base, fault)
            state = self.plan_attempt(journal_id, None, behaviour, fault)
        except Expected as expected:
            self.perform(self.subject.run(base), behaviour, fault, expected)
            return
        outcome = self.perform(self.subject.run(base), behaviour, fault, None)
        assert isinstance(outcome, EffectOutcome)
        assert (outcome.effect_id, outcome.state) == (base, state)

    @precondition(lambda self: self.model)
    @rule(
        data=st.data(),
        behaviour=st.sampled_from(Behaviour),
        fault=FAULT,
    )
    def retry(self, data: st.DataObject, behaviour: Behaviour, fault: object) -> None:
        base = data.draw(st.sampled_from(sorted({key.partition("#")[0] for key in self.model})))
        journal_id = self.latest(base)
        prior = self.model[journal_id][-1]
        call = self.subject.retry(journal_id)
        retryable = prior is S.FAILED or (
            prior is S.UNKNOWN and self.mode is RecoveryMode.IDEMPOTENT_KEY
        )
        try:
            if not retryable:
                raise Expected(RetryNotSafe)
            state = self.plan_attempt(
                journal_id, prior, behaviour, None if fault is S.INTENT_RECORDED else fault
            )
        except Expected as expected:
            self.perform(call, behaviour, fault, expected)
            return
        outcome = self.perform(call, behaviour, fault, None)
        assert (outcome.effect_id, outcome.state) == (journal_id, state)

    @rule(asynchronous=st.booleans())
    def crash_and_recover(self, asynchronous: bool) -> None:
        if isinstance(self.journal, FileEffectJournal):
            self.journal.close()
            assert self.path is not None
            self.journal = FileEffectJournal(self.path)
        self.subject = rig(self.journal, self.mode, self.remote)
        expected: dict[str, EffectState] = {}
        for journal_id, history in self.model.items():
            if history[-1] in UNFINISHED:
                history.extend(closing_path(history))
                expected[journal_id] = history[-1]
        effects = self.subject.effects
        recovered = (
            self.loop.run_until_complete(effects.arecover()) if asynchronous else effects.recover()
        )
        assert recovered == expected

    @rule(base=st.sampled_from(BASES))
    def second_claimant_while_dispatching(self, base: str) -> None:
        snapshot = {key: list(history) for key, history in self.model.items()}
        try:
            journal_id = self.plan_run(base, None)
        except Expected:
            self.model = snapshot
            return
        self.plan_attempt(journal_id, None, Behaviour.APPLIED, None)
        self.remote.gate = asyncio.Event()
        self.remote.entered.clear()
        first = self.loop.create_task(self.subject.run(base))
        self.loop.run_until_complete(asyncio.wait_for(self.remote.entered.wait(), 5))
        with pytest.raises(EffectRecordExists) as conflict:
            self.loop.run_until_complete(self.subject.run(base))
        assert conflict.value.state is S.DISPATCHED
        self.remote.gate.set()
        outcome = self.loop.run_until_complete(first)
        self.remote.gate = None
        assert outcome.state is S.CONFIRMED
        self.calls[journal_id] += 1
        self.executions[journal_id] += 1

    @precondition(lambda self: self.model)
    @rule(data=st.data(), settled=st.sampled_from((S.CONFIRMED, S.HUMAN_REVIEW)))
    def resolve(self, data: st.DataObject, settled: EffectState) -> None:
        base = data.draw(st.sampled_from(sorted({key.partition("#")[0] for key in self.model})))
        journal_id = self.latest(base)
        call = self.subject.effects.resolve(base, settled)
        if self.model[journal_id][-1] is not S.UNKNOWN:
            with pytest.raises(RetryNotSafe):
                self.loop.run_until_complete(call)
            return
        assert self.loop.run_until_complete(call) == (journal_id, settled)
        self.model[journal_id].append(settled)

    @invariant()
    def the_journal_holds_what_the_model_predicts(self) -> None:
        for journal_id, history in self.model.items():
            assert self.journal.history(journal_id) == tuple(history)
            for before, after in itertools.pairwise(history):
                assert after in LEGAL_TRANSITIONS[before]
        for base in BASES:
            if base not in self.model:
                assert self.journal.state_of(base) is None

    @invariant()
    def the_tool_runs_only_as_often_as_the_journal_allows(self) -> None:
        for key, count in self.calls.items():
            history = self.model[key]
            assert count <= history.count(S.DISPATCHED)
            if self.executions[key]:
                assert history[-1] not in (S.FAILED, S.ABANDONED)
            if self.executions[key] > 1:
                assert self.mode is RecoveryMode.IDEMPOTENT_KEY
                assert S.UNKNOWN in history


@pytest.mark.parametrize("mode", [RecoveryMode.IDEMPOTENT_KEY, RecoveryMode.NONE], ids=str)
@pytest.mark.parametrize("durable", [False, True], ids=["memory", "file"])
def test_managed_effects_follow_a_model_of_runs_retries_crashes_and_races(
    tmp_path: Path, durable: bool, mode: RecoveryMode
) -> None:
    directory = tmp_path if durable else None
    run_machine(lambda: ManagedEffectMachine(directory, mode), 60, steps=30)
