import warnings
from pathlib import Path

import pytest

from tystio.agent._internal.runtime.effects.managed import JournalCapabilityWarning, ManagedEffect
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.ext.storage.postgres import PostgresEffectJournal
from tystio.agent.kernel.effects.errors import RetryNotSafe
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.ports.journal import EffectJournal, EffectMeta
from tystio.agent.sdk.security.assembly import ClosedEffectJournal

S = EffectState
NO_KERNEL: Kernel = None  # type: ignore[assignment]
META = EffectMeta((OperationKind.TOOL_CALL, "pay", "charge"), "a" * 64, RecoveryMode.NONE)


class SharedJournal(InMemoryJournal):
    """Claims to be shared with other processes but cannot tell when a dispatch has settled."""

    process_local = False


class DeadlineJournal(InMemoryJournal):
    """Declares a dispatch deadline but cannot tell when it has passed."""

    max_dispatch_seconds = 5


class SettlingSharedJournal(SharedJournal):
    max_dispatch_seconds = 5

    def dispatch_settled(self, effect_id: str) -> bool:
        return True


class UndeclaredJournal:
    """Declares no process_local, so the core presumes it shared; it forwards to memory."""

    durable = False

    def __init__(self) -> None:
        self._inner = InMemoryJournal()

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        self._inner.begin(effect_id, meta)

    def append(self, effect_id: str, state: EffectState) -> None:
        self._inner.append(effect_id, state)

    def state_of(self, effect_id: str) -> EffectState | None:
        return self._inner.state_of(effect_id)

    def meta_of(self, effect_id: str) -> EffectMeta:
        return self._inner.meta_of(effect_id)

    def history(self, effect_id: str) -> tuple[EffectState, ...]:
        return self._inner.history(effect_id)

    def unfinished(self) -> tuple[str, ...]:
        return self._inner.unfinished()


def unknown(journal: EffectJournal, *effect_ids: str) -> None:
    for effect_id in effect_ids:
        journal.begin(effect_id, META)
        for state in (S.AUTHORIZED, S.DISPATCHED, S.UNKNOWN):
            journal.append(effect_id, state)


def capability_warnings(record: list[warnings.WarningMessage]) -> list[str]:
    return [str(w.message) for w in record if issubclass(w.category, JournalCapabilityWarning)]


@pytest.mark.parametrize(
    ("journal_type", "reason"),
    [
        (SharedJournal, "SharedJournal is shared"),
        (DeadlineJournal, "DeadlineJournal declares max_dispatch_seconds"),
    ],
)
async def test_a_journal_that_cannot_settle_dispatches_is_named_once(
    journal_type: type[InMemoryJournal], reason: str
) -> None:
    journal = journal_type()
    unknown(journal, "e1", "e2")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        effects = ManagedEffect(NO_KERNEL, journal, {})
        assert await effects.resolve("e1", S.FAILED) == ("e1", S.FAILED)
        assert await effects.resolve("e2", S.FAILED) == ("e2", S.FAILED)
    [message] = capability_warnings(record)
    assert reason in message
    assert "no callable dispatch_settled" in message
    assert record[0].filename == __file__


async def test_a_journal_that_settles_dispatches_is_not_warned_about() -> None:
    journal = SettlingSharedJournal()
    unknown(journal, "e1")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        effects = ManagedEffect(NO_KERNEL, journal, {})
        await effects.resolve("e1", S.FAILED)
    assert capability_warnings(record) == []


async def test_an_undeclared_journal_is_named_when_it_first_counts_a_dispatch_as_settled() -> None:
    journal = UndeclaredJournal()
    unknown(journal, "e1", "e2")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        effects = ManagedEffect(NO_KERNEL, journal, {})
        assert capability_warnings(record) == []
        await effects.resolve("e1", S.FAILED)
        await effects.resolve("e2", S.FAILED)
    [message] = capability_warnings(record)
    assert "UndeclaredJournal is shared (not process_local)" in message


async def test_each_managed_effect_warns_on_its_own() -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        ManagedEffect(NO_KERNEL, SharedJournal(), {})
        ManagedEffect(NO_KERNEL, SharedJournal(), {})
    assert len(capability_warnings(record)) == 2


async def test_the_journals_in_the_repository_are_not_warned_about(tmp_path: Path) -> None:
    file_journal = FileEffectJournal(tmp_path / "effects.journal")
    journals: list[object] = [
        InMemoryJournal(),
        file_journal,
        PostgresEffectJournal("postgresql://unused.invalid/db"),
        ClosedEffectJournal(),
    ]
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        for journal in journals:
            effects = ManagedEffect(NO_KERNEL, journal, {})  # type: ignore[arg-type]
            if not isinstance(journal, PostgresEffectJournal):
                await effects.arecover()
        closed = ManagedEffect(NO_KERNEL, ClosedEffectJournal(), {})
        with pytest.raises(RetryNotSafe, match="cannot be resolved"):
            await closed.resolve("e1", S.FAILED)
    file_journal.close()
    assert capability_warnings(record) == []
