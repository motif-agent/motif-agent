import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from motif.agent.core.effects.journal import EffectMeta, is_volatile
from motif.agent.core.effects.state import EffectState, RecoveryMode
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.mediation.principal import AdmitRefusal
from motif.agent.core.policy.genesis import StateMode
from motif.agent.ext.replay.guard import FileReplayGuard, ReplayStateInvalid
from motif.agent.ext.storage.anchor import FileHeadAnchor
from motif.agent.ext.storage.chainlog import AnchorFault, AnchorStatus, record_opening
from motif.agent.ext.storage.errors import AnchorMissing, JournalCorrupt
from motif.agent.ext.storage.journal import FileEffectJournal
from motif.agent.ext.storage.state_log import (
    FileStateLog,
    StateLogCorrupt,
    state_log_anchor_fault,
)

KEY = b"k" * 32
META = EffectMeta((OperationKind.TOOL_CALL, "r", "a"), "0" * 64, RecoveryMode.NONE)
START = datetime(2026, 1, 1, tzinfo=UTC)


class CrashingAnchor(FileHeadAnchor):
    crash = False

    def record(self, sequence: int, head_hash: str) -> None:
        if self.crash:
            raise OSError("simulated crash before the anchor write")
        super().record(sequence, head_hash)


def test_a_missing_anchor_does_not_admit_a_log_truncated_to_its_genesis(tmp_path: Path) -> None:
    log_path = tmp_path / "state.log"
    anchor_path = tmp_path / "state.anchor"
    expires = START + timedelta(hours=1)
    log = FileStateLog(log_path, anchor=FileHeadAnchor(anchor_path, KEY))
    guard = FileReplayGuard(log, lambda: START, state_mode=StateMode.BOOTSTRAP)
    log_id = guard.state_log_id
    assert guard.admit("proof", "run-1", expires) is None
    assert guard.admit("proof", "run-2", expires) is AdmitRefusal.REPLAYED
    log.close()
    genesis = log_path.read_bytes().split(b"\n")[0] + b"\n"
    anchor_path.unlink()
    log_path.write_bytes(genesis)
    with pytest.raises(StateLogCorrupt):
        FileStateLog(log_path, anchor=FileHeadAnchor(anchor_path, KEY))
    with pytest.raises(StateLogCorrupt):
        restored = FileStateLog(log_path, anchor=FileHeadAnchor(anchor_path, KEY))
        FileReplayGuard(
            restored, lambda: START, state_mode=StateMode.RESTORE, expected_log_id=log_id
        )


def test_a_journal_recovers_from_a_crash_before_its_first_anchor(tmp_path: Path) -> None:
    anchor = CrashingAnchor(tmp_path / "journal.anchor", KEY)
    journal = FileEffectJournal(tmp_path / "journal.log", anchor, require_anchor=True)
    anchor.crash = True
    with pytest.raises(OSError, match="simulated crash"):
        journal.begin("e1", META)
    reopened = FileEffectJournal(
        tmp_path / "journal.log",
        FileHeadAnchor(tmp_path / "journal.anchor", KEY),
        require_anchor=True,
    )
    assert reopened.anchor_status is AnchorStatus.CAUGHT_UP
    assert reopened.state_of("e1") is EffectState.INTENT_RECORDED
    reopened.append("e1", EffectState.AUTHORIZED)
    reopened.close()
    again = FileEffectJournal(
        tmp_path / "journal.log",
        FileHeadAnchor(tmp_path / "journal.anchor", KEY),
        require_anchor=True,
    )
    assert again.anchor_status is AnchorStatus.VERIFIED
    assert again.history("e1") == (EffectState.INTENT_RECORDED, EffectState.AUTHORIZED)
    again.close()


def test_an_authenticated_journal_without_its_anchor_is_refused(tmp_path: Path) -> None:
    journal = FileEffectJournal(tmp_path / "j.log", FileHeadAnchor(tmp_path / "j.anchor", KEY))
    journal.begin("e1", META)
    journal.close()
    os.unlink(tmp_path / "j.anchor")
    with pytest.raises(AnchorMissing):
        FileEffectJournal(tmp_path / "j.log", FileHeadAnchor(tmp_path / "j.anchor", KEY))


def test_a_fresh_anchored_log_records_a_genesis_anchor(tmp_path: Path) -> None:
    journal = FileEffectJournal(
        tmp_path / "j.log", FileHeadAnchor(tmp_path / "j.anchor", KEY), require_anchor=True
    )
    assert (tmp_path / "j.anchor").exists()
    journal.close()
    reopened = FileEffectJournal(
        tmp_path / "j.log", FileHeadAnchor(tmp_path / "j.anchor", KEY), require_anchor=True
    )
    assert reopened.anchor_status is AnchorStatus.VERIFIED
    reopened.close()


def test_a_deeply_nested_line_is_reported_as_corruption(tmp_path: Path) -> None:
    (tmp_path / "j.log").write_bytes(b"[" * 200_000 + b"\n")
    (tmp_path / "j.log").chmod(0o600)
    with pytest.raises(JournalCorrupt, match="not valid JSON"):
        FileEffectJournal(tmp_path / "j.log")


def test_a_naive_expiry_is_refused_before_it_is_persisted(tmp_path: Path) -> None:
    log = FileStateLog(tmp_path / "state.log")
    guard = FileReplayGuard(log, lambda: START, state_mode=StateMode.BOOTSTRAP)
    with pytest.raises(ValueError, match="no time zone"):
        guard.admit("proof", "run-1", datetime(2026, 1, 2))
    assert len(log.records()) == 1
    assert guard.admit("proof", "run-1", START + timedelta(hours=1)) is None
    log.close()


def test_a_naive_expiry_in_the_log_is_invalid_state(tmp_path: Path) -> None:
    log = FileStateLog(tmp_path / "state.log")
    FileReplayGuard(log, lambda: START, state_mode=StateMode.BOOTSTRAP)
    log.append(
        {
            "type": "consume",
            "key": "proof",
            "run_id": "run-1",
            "expires_at": datetime(2026, 1, 2).isoformat(),
            "observed_at": START.isoformat(),
        }
    )
    log.close()
    with pytest.raises(ReplayStateInvalid):
        FileReplayGuard(
            FileStateLog(tmp_path / "state.log"), lambda: START, state_mode=StateMode.RESTORE
        )


def test_each_anchor_fault_of_a_state_log_has_its_own_message() -> None:
    errors = [state_log_anchor_fault(fault, "log") for fault in AnchorFault]
    assert all(isinstance(error, StateLogCorrupt) for error in errors)
    assert len({str(error) for error in errors}) == len(AnchorFault)


def test_a_record_opening_is_where_canonical_json_starts_the_record() -> None:
    assert record_opening(frozenset({"seq", "prev", "hash"})) == b'{"hash":'
    assert record_opening(frozenset({"seq", "prev", "hash", "auth"})) == b'{"auth":'
    assert record_opening(frozenset({"entry", "seq", "hash"})) == b'{"entry":'


def test_the_file_journal_declares_itself_durable(tmp_path: Path) -> None:
    journal = FileEffectJournal(tmp_path / "journal.log")
    assert journal.durable is True
    assert is_volatile(journal) is False
    journal.close()
