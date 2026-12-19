import shutil
from pathlib import Path

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent.ext.audit.jsonl import JsonlAuditSink, read_audit_log
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.kernel.effects.state import EffectState

FIXTURES = Path(__file__).with_name("fixtures") / "v0_1_1"
NO_KERNEL: Kernel = None  # type: ignore[assignment]


def copied(name: str, directory: Path) -> Path:
    target = directory / name
    shutil.copyfile(FIXTURES / name, target)
    target.chmod(0o600)
    return target


async def test_a_journal_written_by_0_1_1_opens_and_its_open_effects_are_recovered(
    tmp_path: Path,
) -> None:
    path = copied("journal.log", tmp_path)
    journal = FileEffectJournal(path)
    assert journal.state_of("done") is EffectState.CONFIRMED
    assert journal.history("inflight") == (
        EffectState.INTENT_RECORDED,
        EffectState.AUTHORIZED,
        EffectState.DISPATCHED,
    )
    assert await ManagedEffect(NO_KERNEL, journal, {}).arecover() == {
        "inflight": EffectState.UNKNOWN
    }
    journal.close()
    reopened = FileEffectJournal(path)
    assert reopened.state_of("inflight") is EffectState.UNKNOWN
    assert reopened.unfinished() == ()
    reopened.close()


def test_an_audit_log_written_by_0_1_1_is_read_and_extended(tmp_path: Path) -> None:
    path = copied("audit.jsonl", tmp_path)
    before = read_audit_log(path)
    assert [event.event_id for event in before.events] == ["e1"]
    assert not before.torn_tail
    JsonlAuditSink(path).append(before.events[0])
    assert len(read_audit_log(path).events) == 2
