import asyncio
import json
import stat
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from motif.agent.core.digest import digest_of_bytes
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.core.mediation.principal import AdmitRefusal, PrincipalContext, PrincipalRef
from motif.agent.core.policy.genesis import StateMode
from motif.agent.ext.replay.guard import FileReplayGuard, ReplayStateInvalid
from motif.agent.ext.replay.recording import (
    FileRecordVault,
    RecordedFailure,
    Recorder,
    RecordingCorrupt,
    RecordingEntry,
    RecordingLedger,
    RecordVault,
    Replayer,
    ReplayMiss,
    VaultAccessDenied,
    VaultCapacityExceeded,
)
from motif.agent.ext.storage.state_log import FileStateLog

T0 = datetime(2026, 5, 1, tzinfo=UTC)
READERS = frozenset({"replay", "auditor"})
ME = PrincipalRef("user", "u")
OPERATION = Operation(
    kind=OperationKind.MODEL_CALL,
    principal=PrincipalContext(ME, ME, ME, "t"),
    resource="llm",
    action="complete",
    payload_digest="0" * 64,
)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def test_memory_vault_store_read_find_and_access_control() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS)
    vault.store("c1", b"req", b"resp", None, route=OPERATION.route, occurrence=0)
    vault.store("c2", b"req", None, "Boom: x", route=OPERATION.route, occurrence=1)
    first = vault.read("auditor", "c1")
    assert first is not None
    assert (first.request, first.response, first.error) == (b"req", b"resp", None)
    assert first.expires_at == T0 + timedelta(hours=1)
    digest = digest_of_bytes(b"req")
    found = vault.find("replay", digest, 1, route=OPERATION.route)
    assert found is not None and found.call_id == "c2" and found.error == "Boom: x"
    assert vault.find("replay", digest, 2, route=OPERATION.route) is None
    assert vault.read("replay", "missing") is None
    with pytest.raises(VaultAccessDenied, match="reader 'stranger' is not allowed"):
        vault.read("stranger", "c1")
    with pytest.raises(VaultAccessDenied):
        vault.find("stranger", digest, 0, route=OPERATION.route)
    clock.now = T0 + timedelta(hours=1)
    assert vault.read("replay", "c1") is None
    assert vault.find("replay", digest, 0, route=OPERATION.route) is None
    assert vault.purge_expired() == 2
    assert vault.purge_expired() == 0


def test_memory_vault_enforces_count_and_byte_limits() -> None:
    clock = Clock()
    with pytest.raises(ValueError, match="max_recordings"):
        RecordVault(clock, timedelta(1), READERS, max_recordings=0)
    with pytest.raises(ValueError, match="max_bytes"):
        RecordVault(clock, timedelta(1), READERS, max_bytes=0)
    vault = RecordVault(clock, timedelta(minutes=1), READERS, max_recordings=2, max_bytes=100)
    vault.store("a", b"1", b"2", None, route=OPERATION.route, occurrence=0)
    vault.store("b", b"1", None, "err", route=OPERATION.route, occurrence=1)
    with pytest.raises(VaultCapacityExceeded, match="2 recordings and .* recording 'c' is refused"):
        vault.store("c", b"1", b"2", None, route=OPERATION.route, occurrence=2)
    clock.now = T0 + timedelta(minutes=2)
    vault.store("c", b"1", b"2", None, route=OPERATION.route, occurrence=3)
    with pytest.raises(VaultCapacityExceeded, match="limits 2 and 100"):
        vault.store("big", b"x" * 100, None, None, route=OPERATION.route, occurrence=0)


def test_file_vault_persists_recordings_owner_only(tmp_path: Path) -> None:
    clock = Clock()
    directory = tmp_path / "vault"
    vault = FileRecordVault(directory, clock, timedelta(hours=1), READERS)
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    vault.store("c1", b"req", b"resp", None, route=OPERATION.route, occurrence=0)
    vault.store("c2", b"req", None, "Boom: x", route=OPERATION.route, occurrence=1)
    files = sorted(directory.iterdir())
    assert [p.name.split("-")[0] for p in files] == ["000000000001", "000000000002"]
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in files)
    document = json.loads(files[0].read_bytes())
    assert document["request_digest"] == digest_of_bytes(b"req")
    assert document["response"] == "cmVzcA=="
    reopened = FileRecordVault(directory, clock, timedelta(hours=1), READERS)
    reopened.store("c3", b"other", b"r", None, route=OPERATION.route, occurrence=0)
    assert sorted(p.name[:12] for p in directory.iterdir())[-1] == "000000000003"
    found = reopened.find("replay", digest_of_bytes(b"req"), 1, route=OPERATION.route)
    assert found is not None and found.response is None and found.error == "Boom: x"
    read = reopened.read("auditor", "c1")
    assert read is not None and read.response == b"resp"
    assert reopened.read("auditor", "zzz") is None
    assert reopened.find("replay", digest_of_bytes(b"req"), 5, route=OPERATION.route) is None
    with pytest.raises(VaultAccessDenied):
        reopened.read("x", "c1")
    with pytest.raises(VaultAccessDenied):
        reopened.find("x", "d", 0, route=OPERATION.route)
    clock.now = T0 + timedelta(hours=2)
    assert reopened.read("auditor", "c1") is None
    assert reopened.purge_expired() == 3
    assert list(directory.iterdir()) == []
    assert reopened.purge_expired() == 0


def test_file_vault_limits(tmp_path: Path) -> None:
    clock = Clock()
    with pytest.raises(ValueError, match="max_recordings"):
        FileRecordVault(tmp_path, clock, timedelta(1), READERS, max_recordings=0)
    with pytest.raises(ValueError, match="max_recording_bytes"):
        FileRecordVault(tmp_path, clock, timedelta(1), READERS, max_recording_bytes=0)
    vault = FileRecordVault(
        tmp_path / "v",
        clock,
        timedelta(minutes=1),
        READERS,
        max_recordings=1,
        max_recording_bytes=10,
    )
    with pytest.raises(VaultCapacityExceeded, match="recording too large: 12 bytes"):
        vault.store("c", b"0123456789", None, "e", route=OPERATION.route, occurrence=0)
    vault.store("c1", b"a", None, None, route=OPERATION.route, occurrence=0)
    with pytest.raises(VaultCapacityExceeded, match="1 recordings are held .*limit 1"):
        vault.store("c2", b"b", None, None, route=OPERATION.route, occurrence=0)
    clock.now = T0 + timedelta(minutes=5)
    vault.store("c2", b"b", None, None, route=OPERATION.route, occurrence=1)
    assert [r.name[:12] for r in sorted((tmp_path / "v").iterdir())] == ["000000000002"]


@pytest.mark.parametrize(
    "document",
    [
        b"not json",
        b"{}",
        json.dumps(
            {
                "call_id": "c",
                "request": "!!",
                "response": None,
                "error": None,
                "expires_at": "2030-01-01T00:00:00+00:00",
                "request_digest": "x",
            }
        ).encode(),
        json.dumps(
            {
                "call_id": "c",
                "request": "cmVx",
                "response": None,
                "error": None,
                "expires_at": "2030-01-01T00:00:00+00:00",
                "request_digest": "x",
            }
        ).encode(),
        json.dumps(
            {
                "call_id": "c",
                "request": None,
                "response": None,
                "error": None,
                "expires_at": "2030-01-01T00:00:00+00:00",
                "request_digest": "x",
            }
        ).encode(),
        json.dumps(
            {
                "call_id": "c",
                "request": "cmVx",
                "response": None,
                "error": None,
                "expires_at": "soon",
                "request_digest": digest_of_bytes(b"req"),
            }
        ).encode(),
    ],
)
def test_file_vault_reports_corrupt_recordings(tmp_path: Path, document: bytes) -> None:
    vault = FileRecordVault(tmp_path, Clock(), timedelta(hours=1), READERS)
    (tmp_path / "000000000007-x.recording.json").write_bytes(document)
    (tmp_path / "notes.txt").write_text("ignored")
    with pytest.raises(RecordingCorrupt, match="recording '000000000007-x.recording.json'"):
        vault.read("replay", "c")
    reopened = FileRecordVault(tmp_path, Clock(), timedelta(hours=1), READERS)
    reopened.store("c2", b"req", b"resp", None, route=OPERATION.route, occurrence=0)
    stored = sorted(path.name for path in tmp_path.glob("*.recording.json"))
    assert stored[0] == "000000000007-x.recording.json"
    assert stored[1].startswith("000000000008-")


async def test_recorder_records_successes_and_failures_and_replayer_reproduces_them() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS)
    ledger = RecordingLedger()

    async def live(content: bytes, operation: Operation) -> bytes:
        if content == b"bad":
            raise RuntimeError("upstream down")
        return content.upper()

    recorder = Recorder(vault, ledger, clock, label="llm", model_id="m1", prompt_version="v2")
    recorded = recorder.wrap(live)
    assert await recorded(b"hi", OPERATION) == b"HI"
    with pytest.raises(RuntimeError, match="upstream down"):
        await recorded(b"bad", OPERATION)
    assert await recorded(b"hi", OPERATION) == b"HI"
    entries = ledger.entries()
    assert [(e.call_id, e.outcome) for e in entries] == [
        ("llm-1", "ok"),
        ("llm-2", "error"),
        ("llm-3", "ok"),
    ]
    assert entries[0].request_digest == digest_of_bytes(b"hi")
    assert entries[0].response_digest == digest_of_bytes(b"HI")
    assert entries[1].response_digest is None
    assert (entries[0].model_id, entries[0].prompt_version, entries[0].label) == ("m1", "v2", "llm")
    assert entries[0].recorded_at == T0
    failure = vault.read("auditor", "llm-2")
    assert failure is not None and failure.error == "RuntimeError"

    replayer = Replayer(vault)
    replay = replayer.adapter()
    assert await replay(b"hi", OPERATION) == b"HI"
    assert await replay(b"hi", OPERATION) == b"HI"
    with pytest.raises(RecordedFailure, match="^RuntimeError$"):
        await replay(b"bad", OPERATION)
    with pytest.raises(ReplayMiss, match="no recording for digest"):
        await replay(b"hi", OPERATION)
    assert (replayer.hits, replayer.misses, replayer.live_calls) == (3, 1, 0)


async def test_recorder_uses_given_call_ids_and_replayer_falls_back() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS)
    ids = iter(["given", None])
    recorder = Recorder(vault, RecordingLedger(), clock, label="tool", call_id=lambda: next(ids))

    async def echo(content: bytes, operation: Operation) -> bytes:
        return content

    wrapped = recorder.wrap(echo)
    await wrapped(b"a", OPERATION)
    await wrapped(b"b", OPERATION)
    assert vault.read("auditor", "given") is not None
    assert vault.read("auditor", "tool-2") is not None
    vault.store("empty", b"z", None, None, route=OPERATION.route, occurrence=0)

    replayer = Replayer(vault, reader="auditor", fallback=echo)
    adapter = replayer.adapter()
    assert await adapter(b"new", OPERATION) == b"new"
    with pytest.raises(RecordedFailure, match="no response was recorded"):
        await adapter(b"z", OPERATION)
    assert (replayer.hits, replayer.misses, replayer.live_calls) == (1, 1, 1)
    with pytest.raises(VaultAccessDenied):
        await Replayer(vault, reader="nobody").adapter()(b"a", OPERATION)


class MemoryLog:
    def __init__(self, records: list[Mapping[str, Any]] | None = None) -> None:
        self.items: list[Mapping[str, Any]] = list(records or [])
        self.fail: BaseException | None = None

    def records(self) -> list[Mapping[str, Any]]:
        return list(self.items)

    def append(self, record: Mapping[str, Any]) -> None:
        if self.fail is not None:
            raise self.fail
        self.items.append(dict(record))


def consume(key: str, run_id: str, expires: datetime, observed: datetime) -> dict[str, str]:
    return {
        "type": "consume",
        "key": key,
        "run_id": run_id,
        "expires_at": expires.isoformat(),
        "observed_at": observed.isoformat(),
    }


def bootstrapped(clock: Clock, **options: Any) -> tuple[FileReplayGuard, MemoryLog]:
    log = MemoryLog()
    return FileReplayGuard(log, clock, state_mode=StateMode.BOOTSTRAP, **options), log


def test_guard_admits_once_per_run_and_persists(tmp_path: Path) -> None:
    clock = Clock()
    path = tmp_path / "replay.log"
    with FileStateLog(path) as log:
        guard = FileReplayGuard(log, clock, state_mode=StateMode.BOOTSTRAP)
        assert guard.durable is True
        assert guard.state_mode is StateMode.BOOTSTRAP
        assert guard.state_anchored is False
        expires = T0 + timedelta(minutes=10)
        assert guard.admit("proof", "run-1", expires) is None
        assert guard.admit("proof", "run-1", expires) is None
        assert guard.admit("proof", "run-2", expires) is AdmitRefusal.REPLAYED
        log_id = guard.state_log_id
        assert len(log.records()) == 2
    with FileStateLog(path) as log:
        restored = FileReplayGuard(log, clock, state_mode=StateMode.RESTORE, expected_log_id=log_id)
        assert restored.admit("proof", "run-2", expires) is AdmitRefusal.REPLAYED
        assert restored.admit("other", "run-2", expires) is None
        clock.now = T0 + timedelta(minutes=16)
        assert restored.admit("proof", "run-2", T0 + timedelta(hours=1)) is None
    with FileStateLog(path) as log:
        with pytest.raises(ReplayStateInvalid, match="log_id does not match"):
            FileReplayGuard(log, clock, state_mode=StateMode.RESTORE, expected_log_id="f" * 32)


def test_guard_refusals() -> None:
    clock = Clock()
    guard, log = bootstrapped(clock, max_entries=1)
    expires = T0 + timedelta(minutes=1)
    with pytest.raises(ValueError, match="no time zone"):
        guard.admit("k", "r", datetime(2026, 1, 1))
    assert guard.admit("\ud800", "r", expires) is AdmitRefusal.UNENCODABLE
    assert guard.admit("k" * 600, "r", expires) is AdmitRefusal.ENTRY_TOO_LARGE
    assert guard.admit("k1", "r", expires) is None
    assert guard.admit("k2", "r", expires) is AdmitRefusal.CAPACITY
    clock.now = T0 + timedelta(minutes=10)
    assert guard.admit("k2", "r", T0 + timedelta(hours=1)) is None
    clock.now = T0
    assert guard.admit("k3", "r", expires) is AdmitRefusal.CLOCK_REGRESSED
    clock.now = T0 + timedelta(minutes=8)
    assert guard.admit("k2", "r", T0 + timedelta(hours=1)) is None
    recorded = [r for r in log.items if r.get("type") == "consume"]
    assert recorded[-1]["observed_at"] == (T0 + timedelta(minutes=10)).isoformat()


def test_guard_state_failures() -> None:
    clock = Clock()
    guard, log = bootstrapped(clock)
    log.fail = OSError("disk")
    assert guard.admit("k", "r", T0 + timedelta(minutes=1)) is AdmitRefusal.STATE_FAILED
    log.fail = None
    assert guard.admit("k", "r", T0 + timedelta(minutes=1)) is AdmitRefusal.STATE_FAILED
    other, other_log = bootstrapped(clock)
    other_log.fail = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        other.admit("k", "r", T0 + timedelta(minutes=1))
    other_log.fail = None
    assert other.admit("k", "r", T0 + timedelta(minutes=1)) is AdmitRefusal.STATE_FAILED


def test_guard_construction_errors() -> None:
    clock = Clock()
    with pytest.raises(ValueError, match="max_entries"):
        FileReplayGuard(MemoryLog(), clock, state_mode=StateMode.BOOTSTRAP, max_entries=0)
    with pytest.raises(ValueError, match="expected_log_id: requires state_mode=restore"):
        FileReplayGuard(
            MemoryLog(), clock, state_mode=StateMode.BOOTSTRAP, expected_log_id="a" * 32
        )
    with pytest.raises(ReplayStateInvalid, match="restore requires an existing log"):
        FileReplayGuard(MemoryLog(), clock, state_mode=StateMode.RESTORE)
    _, log = bootstrapped(clock)
    with pytest.raises(ReplayStateInvalid, match="bootstrap requires an empty log"):
        FileReplayGuard(log, clock, state_mode=StateMode.BOOTSTRAP)

    class Anchored(MemoryLog):
        anchored = True

    guard = FileReplayGuard(Anchored(), clock, state_mode=StateMode.BOOTSTRAP)
    assert guard.state_anchored is True


def restore_with(
    *records: Mapping[str, Any], max_entries: int = 10, clock: Clock | None = None
) -> FileReplayGuard:
    _, log = bootstrapped(Clock())
    log.items.extend(records)
    return FileReplayGuard(
        log, clock or Clock(), state_mode=StateMode.RESTORE, max_entries=max_entries
    )


LATER = T0 + timedelta(hours=1)


@pytest.mark.parametrize(
    ("records", "message"),
    [
        ([{"type": "other"}], "has an unknown shape"),
        ([{**consume("k", "r", LATER, T0), "extra": 1}], "has an unknown shape"),
        (
            [{k: v for k, v in consume("k", "r", LATER, T0).items() if k != "observed_at"}],
            "observed_at: missing; the log predates clock tracking",
        ),
        ([{**consume("k", "r", LATER, T0), "key": 1}], "key: must be a string"),
        ([consume("k" * 600, "r", LATER, T0)], "exceeds the replay entry bound"),
        ([{**consume("k", "r", LATER, T0), "observed_at": "2026-01-01T00:00:00"}], "no time zone"),
        ([consume("k", "r", LATER, T0), consume("k", "s", LATER, T0)], "proof consumed twice"),
        (
            [consume("a", "r", LATER, T0 + timedelta(minutes=1)), consume("b", "r", LATER, T0)],
            "observed_at: decreases",
        ),
        (
            [consume("a", "r", LATER, T0), consume("b", "r", LATER, T0)],
            "exceed the replay capacity",
        ),
    ],
)
def test_guard_restore_refuses_invalid_records(
    records: list[Mapping[str, Any]], message: str
) -> None:
    with pytest.raises(ReplayStateInvalid, match=message):
        restore_with(*records, max_entries=1 if "capacity" in message else 10)


def test_guard_restore_forgets_expired_and_allows_reuse_after_expiry() -> None:
    early = T0 + timedelta(minutes=1)
    clock = Clock()
    clock.now = T0 + timedelta(minutes=8)
    guard = restore_with(
        consume("k", "r1", early, T0),
        consume("k", "r2", LATER, T0 + timedelta(minutes=7)),
        consume("x", "r1", early, T0 + timedelta(minutes=7)),
        max_entries=1,
        clock=clock,
    )
    assert guard.admit("k", "r3", LATER) is AdmitRefusal.REPLAYED
    assert guard.admit("k", "r2", LATER) is None
    assert guard.admit("y", "r1", LATER) is AdmitRefusal.CAPACITY


def test_two_file_vaults_on_one_directory_keep_both_recordings(tmp_path: Path) -> None:
    first = FileRecordVault(tmp_path, Clock(), timedelta(hours=1), READERS)
    second = FileRecordVault(tmp_path, Clock(), timedelta(hours=1), READERS)
    first.store("a-1", b"ping", b"seen by the first", None, route=OPERATION.route, occurrence=0)
    second.store("b-1", b"ping", b"seen by the second", None, route=OPERATION.route, occurrence=1)
    assert len(list(tmp_path.glob("*.recording.json"))) == 2
    kept = [first.read("replay", call_id) for call_id in ("a-1", "b-1")]
    assert [None if r is None else r.response for r in kept] == [
        b"seen by the first",
        b"seen by the second",
    ]
    third = FileRecordVault(tmp_path, Clock(), timedelta(hours=1), READERS)
    third.store("c-1", b"ping", b"later", None, route=OPERATION.route, occurrence=2)
    assert sorted(path.name[:12] for path in tmp_path.glob("*.recording.json")) == [
        "000000000001",
        "000000000001",
        "000000000002",
    ]


def test_a_recording_whose_expiry_has_no_time_zone_is_reported_as_corrupt(
    tmp_path: Path,
) -> None:
    vault = FileRecordVault(tmp_path, Clock(), timedelta(hours=1), READERS)
    vault.store("c1", b"req", b"resp", None, route=OPERATION.route, occurrence=0)
    (path,) = tmp_path.glob("*.recording.json")
    document = json.loads(path.read_bytes())
    document["expires_at"] = "2030-01-01T00:00:00"
    path.write_text(json.dumps(document))
    with pytest.raises(RecordingCorrupt, match=f"recording '{path.name}' cannot be read"):
        vault.read("replay", "c1")
    with pytest.raises(RecordingCorrupt, match="cannot be read"):
        vault.purge_expired()


async def test_a_recording_keeps_credential_named_values_withheld_and_still_replays(
    tmp_path: Path,
) -> None:
    clock = Clock()
    vault = FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS)
    recorder = Recorder(vault, RecordingLedger(), clock, label="llm")
    request = json.dumps(
        {
            "body": {
                "prompt": "hi",
                "max_tokens": 64,
                "apiKey": "sk-REQ",
                "nested": [{"Session_Id": "s-REQ"}],
            }
        }
    ).encode()

    async def upstream(content: bytes, operation: Operation) -> bytes:
        return b'{"answer":"ok"}'

    assert await recorder.wrap(upstream)(request, OPERATION) == b'{"answer":"ok"}'
    kept = vault.read("auditor", "llm-1")
    assert kept is not None
    assert b"sk-REQ" not in kept.request and b"s-REQ" not in kept.request
    body = json.loads(kept.request)["body"]
    assert (body["prompt"], body["max_tokens"], body["apiKey"]) == ("hi", 64, "[withheld]")
    assert all(b"sk-REQ" not in path.read_bytes() for path in tmp_path.iterdir())
    reopened = FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS)
    assert await Replayer(reopened).adapter()(request, OPERATION) == b'{"answer":"ok"}'


async def test_a_recorder_without_redaction_keeps_only_the_failure_type(tmp_path: Path) -> None:
    clock = Clock()
    vault = FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS)
    recorder = Recorder(vault, RecordingLedger(), clock, label="llm")

    async def failing(content: bytes, operation: Operation) -> bytes:
        raise RuntimeError("token sk-ERR was rejected")

    with pytest.raises(RuntimeError):
        await recorder.wrap(failing)(b"q", OPERATION)
    kept = vault.read("auditor", "llm-1")
    assert kept is not None and kept.error == "RuntimeError"
    assert all(b"sk-ERR" not in path.read_bytes() for path in tmp_path.iterdir())


def test_a_recording_purged_between_listing_and_reading_counts_as_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock()
    vault = FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS)
    vault.store("c1", b"req", b"resp", None, route=OPERATION.route, occurrence=0)
    listed = sorted(tmp_path.glob("*.recording.json"))
    vanished = tmp_path / f"000000000099-{'0' * 16}-gone.recording.json"
    monkeypatch.setattr(vault, "_files", lambda: [*listed, vanished])
    found = vault.find("replay", digest_of_bytes(b"req"), 0, route=OPERATION.route)
    assert found is not None and found.call_id == "c1"
    assert vault.read("auditor", "gone") is None
    clock.now = T0 + timedelta(hours=2)
    assert vault.purge_expired() == 1


async def test_a_full_vault_refuses_a_call_before_it_runs() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS, max_recordings=1)
    ran: list[bytes] = []

    async def transfer(content: bytes, operation: Operation) -> bytes:
        ran.append(content)
        return b"done"

    recorded = Recorder(vault, RecordingLedger(), clock, label="tool").wrap(transfer)
    assert await recorded(b"first", OPERATION) == b"done"
    with pytest.raises(VaultCapacityExceeded, match="capacity exceeded"):
        await recorded(b"second", OPERATION)
    assert ran == [b"first"]


async def test_a_file_vault_refuses_a_call_whose_request_alone_is_too_large(tmp_path: Path) -> None:
    clock = Clock()
    vault = FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS, max_recording_bytes=8)
    ran: list[bytes] = []

    async def transfer(content: bytes, operation: Operation) -> bytes:
        ran.append(content)
        return b"done"

    recorded = Recorder(vault, RecordingLedger(), clock, label="tool").wrap(transfer)
    with pytest.raises(VaultCapacityExceeded, match="too large"):
        await recorded(b"0123456789", OPERATION)
    assert ran == []


@pytest.mark.parametrize("kind", ["memory", "file"])
async def test_concurrent_calls_reserve_room_so_only_recordable_calls_run(
    kind: str, tmp_path: Path
) -> None:
    clock = Clock()
    vault: RecordVault | FileRecordVault = (
        RecordVault(clock, timedelta(hours=1), READERS, max_recordings=1)
        if kind == "memory"
        else FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS, max_recordings=1)
    )
    ran: list[bytes] = []
    gate = asyncio.Event()

    async def transfer(content: bytes, operation: Operation) -> bytes:
        ran.append(content)
        await gate.wait()
        return b"done"

    recorded = Recorder(vault, RecordingLedger(), clock, label="tool").wrap(transfer)
    first = asyncio.ensure_future(recorded(b"a", OPERATION))
    await asyncio.sleep(0)
    with pytest.raises(VaultCapacityExceeded, match="reserved"):
        await asyncio.wait_for(recorded(b"b", OPERATION), 1)
    gate.set()
    assert await first == b"done"
    assert ran == [b"a"]


async def test_a_cancelled_call_gives_its_reservation_back() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS, max_recordings=1)

    async def hang(content: bytes, operation: Operation) -> bytes:
        await asyncio.Event().wait()
        return b""

    async def echo(content: bytes, operation: Operation) -> bytes:
        return content

    recorder = Recorder(vault, RecordingLedger(), clock, label="tool")
    pending = asyncio.ensure_future(recorder.wrap(hang)(b"a", OPERATION))
    await asyncio.sleep(0)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert await recorder.wrap(echo)(b"b", OPERATION) == b"b"


class BrokenLedger(RecordingLedger):
    def append(self, entry: RecordingEntry) -> None:
        raise OSError("ledger disk full")


async def test_a_recording_failure_after_a_call_ran_returns_the_result_and_is_reported() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS, max_bytes=16)
    ran: list[bytes] = []

    async def transfer(content: bytes, operation: Operation) -> bytes:
        ran.append(content)
        return b"x" * 32

    recorder = Recorder(vault, RecordingLedger(), clock, label="tool")
    assert await recorder.wrap(transfer)(b"pay", OPERATION) == b"x" * 32
    assert ran == [b"pay"]
    [(call_id, failure)] = recorder.unrecorded
    assert call_id == "tool-1"
    assert isinstance(failure, VaultCapacityExceeded)
    assert vault.read("auditor", "tool-1") is None


async def test_a_ledger_failure_keeps_the_original_call_error() -> None:
    clock = Clock()
    vault = RecordVault(clock, timedelta(hours=1), READERS)

    async def failing(content: bytes, operation: Operation) -> bytes:
        raise RuntimeError("upstream down")

    recorder = Recorder(vault, BrokenLedger(), clock, label="tool")
    with pytest.raises(RuntimeError, match="upstream down"):
        await recorder.wrap(failing)(b"q", OPERATION)
    [(call_id, failure)] = recorder.unrecorded
    assert call_id == "tool-1"
    assert isinstance(failure, OSError)


async def test_a_recorder_names_an_unprintable_failure_by_its_type(tmp_path: Path) -> None:
    class Unprintable(Exception):
        def __str__(self) -> str:
            raise ValueError("cannot print")

    clock = Clock()
    vault = FileRecordVault(tmp_path, clock, timedelta(hours=1), READERS, max_recordings=2)
    recorder = Recorder(vault, RecordingLedger(), clock, label="llm", redact=lambda text: text)

    async def failing(content: bytes, operation: Operation) -> bytes:
        raise Unprintable

    with pytest.raises(Unprintable):
        await recorder.wrap(failing)(b"q", OPERATION)
    kept = vault.read("auditor", "llm-1")
    assert kept is not None and kept.error == "Unprintable"

    async def upstream(content: bytes, operation: Operation) -> bytes:
        return b"ok"

    assert await recorder.wrap(upstream)(b"q2", OPERATION) == b"ok"
