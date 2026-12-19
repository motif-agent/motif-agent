import itertools
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import pytest
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from tystio.agent._internal.runtime.effects.slot import effect_slot
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.effects.errors import EffectAlreadyRecorded, IllegalTransition
from tystio.agent.kernel.effects.state import LEGAL_TRANSITIONS, EffectState, RecoveryMode
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.ports.journal import EffectJournal, EffectMeta, JournalWrite, journal_traits

S = EffectState
UNFINISHED = frozenset({S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED})
BASES = ("a", "b")
NAMES = ("a", "a#1", "a#2", "b", "b#1")
METAS = (
    EffectMeta(
        (OperationKind.TOOL_CALL, "pay", "charge"),
        snapshot_of({"order": 1}).digest,
        RecoveryMode.IDEMPOTENT_KEY,
    ),
    EffectMeta(
        (OperationKind.TOOL_CALL, "pay", "charge"),
        snapshot_of({"order": 2}).digest,
        RecoveryMode.STATUS_LOOKUP,
    ),
)
_NAMESPACES = itertools.count(1)


@dataclass
class JournalModel:
    """What a journal must hold: one history and one meta per effect id, nothing else."""

    histories: dict[str, list[EffectState]] = field(default_factory=dict)
    metas: dict[str, EffectMeta] = field(default_factory=dict)

    def begin(self, name: str, meta: EffectMeta) -> bool:
        if name in self.histories:
            return False
        self.histories[name] = [S.INTENT_RECORDED]
        self.metas[name] = meta
        return True

    def append(self, name: str, state: EffectState) -> bool:
        history = self.histories.get(name)
        if history is None or state not in LEGAL_TRANSITIONS[history[-1]]:
            return False
        history.append(state)
        return True

    def copy(self) -> "JournalModel":
        return JournalModel(
            {name: list(history) for name, history in self.histories.items()}, dict(self.metas)
        )

    def slot(self, base: str) -> tuple[int, EffectState | None, tuple[EffectState, ...]]:
        """The latest generation of ``base`` whose intent matches the first one."""
        if base not in self.histories:
            return 0, None, ()
        generation = 0
        while self.metas.get(f"{base}#{generation + 1}") == self.metas[base]:
            generation += 1
        name = base if generation == 0 else f"{base}#{generation}"
        return generation, self.histories[name][-1], tuple(self.histories[name])


WRITES = st.lists(
    st.one_of(
        st.tuples(st.just("begin"), st.sampled_from(NAMES), st.sampled_from(METAS)),
        st.tuples(st.just("append"), st.sampled_from(NAMES), st.sampled_from(list(S))),
    ),
    min_size=1,
    max_size=5,
)


class Harness(Protocol):
    journal: EffectJournal

    @property
    def expire(self) -> Callable[[], None]: ...

    @property
    def reopen(self) -> Callable[[EffectJournal], EffectJournal] | None: ...


class JournalMachine(RuleBasedStateMachine):
    """Drives a journal and a ``JournalModel`` with the same calls; their answers must agree."""

    def __init__(self, harness: Harness) -> None:
        super().__init__()
        self.harness = harness
        self.prefix = f"m{next(_NAMESPACES)}-"
        self.model = JournalModel()

    @property
    def journal(self) -> EffectJournal:
        return self.harness.journal

    def named(self, name: str) -> str:
        return self.prefix + name

    @rule(name=st.sampled_from(NAMES), meta=st.sampled_from(METAS))
    def begin(self, name: str, meta: EffectMeta) -> None:
        if name in self.model.histories:
            with pytest.raises(EffectAlreadyRecorded, match="already has a record"):
                self.journal.begin(self.named(name), meta)
            return
        self.journal.begin(self.named(name), meta)
        assert self.model.begin(name, meta)

    @precondition(lambda self: self.model.histories)
    @rule(data=st.data(), state=st.sampled_from(list(S)))
    def append(self, data: st.DataObject, state: EffectState) -> None:
        name = data.draw(st.sampled_from(sorted(self.model.histories)), label="name")
        before = self.model.histories[name][-1]
        if state in LEGAL_TRANSITIONS[before]:
            self.journal.append(self.named(name), state)
            assert self.model.append(name, state)
        else:
            with pytest.raises(IllegalTransition):
                self.journal.append(self.named(name), state)

    @precondition(lambda self: journal_traits(self.harness.journal).write_many is not None)
    @rule(writes=WRITES)
    def write_many(self, writes: list[tuple[str, str, object]]) -> None:
        write_many = journal_traits(self.journal).write_many
        assert write_many is not None
        batch: list[JournalWrite] = []
        expected: list[bool] = []
        preview = self.model.copy()
        for kind, name, detail in writes:
            if kind == "begin":
                assert isinstance(detail, EffectMeta)
                batch.append(JournalWrite(self.named(name), S.INTENT_RECORDED, detail))
                expected.append(preview.begin(name, detail))
            else:
                assert isinstance(detail, EffectState)
                batch.append(JournalWrite(self.named(name), detail))
                expected.append(preview.append(name, detail))
        outcomes = write_many(batch)
        assert [outcome is None for outcome in outcomes] == expected
        for outcome in outcomes:
            assert outcome is None or isinstance(outcome, IllegalTransition | KeyError)
        self.model = preview

    @precondition(lambda self: self.harness.reopen is not None)
    @rule()
    def reopen(self) -> None:
        reopen = self.harness.reopen
        assert reopen is not None
        self.harness.journal = reopen(self.journal)

    @invariant()
    def records_agree(self) -> None:
        for name in NAMES:
            history = self.model.histories.get(name)
            if history is None:
                assert self.journal.state_of(self.named(name)) is None
                continue
            assert self.journal.state_of(self.named(name)) is history[-1]
            assert self.journal.history(self.named(name)) == tuple(history)
            assert self.journal.meta_of(self.named(name)) == self.model.metas[name]

    @invariant()
    def histories_only_take_legal_steps(self) -> None:
        for history in self.model.histories.values():
            assert history[0] is S.INTENT_RECORDED
            for before, after in itertools.pairwise(history):
                assert after in LEGAL_TRANSITIONS[before]

    @invariant()
    def unfinished_lists_the_open_records(self) -> None:
        self.harness.expire()
        mine = {
            effect_id[len(self.prefix) :]
            for effect_id in self.journal.unfinished()
            if effect_id.startswith(self.prefix)
        }
        assert mine == {
            name for name, history in self.model.histories.items() if history[-1] in UNFINISHED
        }

    @invariant()
    def generations_follow_the_same_intent(self) -> None:
        for base in BASES:
            slot = effect_slot(self.journal, self.named(base))
            assert (slot.generation, slot.state, slot.history) == self.model.slot(base)


__all__ = ["JournalMachine", "JournalModel"]
