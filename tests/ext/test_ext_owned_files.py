import json
import os
import stat
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tystio.agent._internal.runtime.receipts import ReceiptAuthority
from tystio.agent._internal.runtime.runs.run_identity import OpenRuns
from tystio.agent.ext import fileio
from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.ext.audit.outbox import (
    OutboxAuditSink,
    OutboxShipper,
    offset_path,
    quarantine_path,
)
from tystio.agent.ext.audit.sqlite import SqliteAuditSink
from tystio.agent.ext.replay.recording import (
    FileRecordVault,
    RecordedFailure,
    Recorder,
    RecordingCorrupt,
    RecordingEntry,
    RecordingLedger,
    RecordingUnvouched,
    Replayer,
)
from tystio.agent.ext.storage.anchor import FileHeadAnchor
from tystio.agent.ext.storage.errors import AnchorCorrupt, JournalCorrupt
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.ext.storage.ledger import FileRecordingLedger
from tystio.agent.ext.storage.records import JsonRecordStore, RecordCorrupt
from tystio.agent.ext.storage.state_log import FileStateLog, StateLogCorrupt
from tystio.agent.ext.trust.asymmetric import (
    Ed25519Signer,
    Ed25519Verifier,
    KeyRing,
    KeyRingVerifier,
    generate_private_key,
)
from tystio.agent.kernel.audit import AuditEvent, AuditEventType, AuditUnavailable
from tystio.agent.kernel.digest import digest_of_bytes, snapshot_of
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.kernel.principal import PrincipalContext, PrincipalRef
from tystio.agent.kernel.receipts import Receipt, ReceiptState, Verdict, signed_receipt_bytes
from tystio.agent.kernel.signing import FIXED_KEY_STATE, key_state_of
from tystio.agent.sdk.security.config import MIN_SIGNING_KEY_BYTES

T0 = datetime(2026, 1, 1, tzinfo=UTC)
KEY = b"k" * 32
SECRET = b"victim secret without a line end"
ME = PrincipalRef("user", "u")
OPERATION = Operation(
    OperationKind.MODEL_CALL, PrincipalContext(ME, ME, ME, "t"), "draft", "complete", "0" * 64
)


def clock() -> datetime:
    return T0


def event(number: int) -> AuditEvent:
    return AuditEvent(
        event_id=f"e{number}",
        timestamp=T0,
        event_type=AuditEventType.RUN_STARTED,
        run_id="run",
    )


def nothing_shipped(records: Sequence[Mapping[str, Any]]) -> None:
    return None


def victim_file(tmp_path: Path) -> Path:
    victim = tmp_path / "victim" / "secret"
    victim.parent.mkdir()
    victim.write_bytes(SECRET)
    victim.chmod(0o640)
    return victim


def linked(path: Path, target: Path) -> Path:
    path.symlink_to(target)
    return path


def unchanged(victim: Path) -> bool:
    return victim.read_bytes() == SECRET and stat.S_IMODE(victim.stat().st_mode) == 0o640


@pytest.fixture
def open_umask() -> Iterator[None]:
    previous = os.umask(0)
    try:
        yield
    finally:
        os.umask(previous)


def test_an_append_never_goes_through_a_planted_link(tmp_path: Path) -> None:
    victim = victim_file(tmp_path)
    path = linked(tmp_path / "audit.jsonl", victim)
    with pytest.raises(fileio.NotOwnFile, match="is a symbolic link, which is not followed"):
        fileio.append_owned(path, b"line\n", durable=False, tighten_exposed=True)
    assert unchanged(victim)
    dangling = linked(tmp_path / "other.jsonl", tmp_path / "victim" / "created")
    with pytest.raises(fileio.NotOwnFile, match="is a symbolic link"):
        fileio.append_owned(dangling, b"line\n", durable=True)
    assert not (tmp_path / "victim" / "created").exists()
    with pytest.raises(AuditUnavailable, match="is a symbolic link"):
        JsonlAuditSink(path).append(event(1))
    assert unchanged(victim)


def test_an_append_refuses_a_file_that_is_shared_or_not_this_users(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    victim = victim_file(tmp_path)
    path = tmp_path / "audit.jsonl"
    os.link(victim, path)
    with pytest.raises(fileio.NotOwnFile, match="has 2 hard links, exactly 1 is expected"):
        fileio.append_owned(path, b"line\n", durable=False, tighten_exposed=True)
    assert unchanged(victim)
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    with pytest.raises(fileio.NotOwnFile, match="is not a regular file"):
        fileio.append_owned(pipe, b"line\n", durable=False)
    own = tmp_path / "own.jsonl"
    fileio.append_owned(own, b"first\n", durable=False)
    monkeypatch.setattr(os, "geteuid", lambda: own.stat().st_uid + 1)
    with pytest.raises(fileio.NotOwnFile, match="belongs to user"):
        fileio.append_owned(own, b"second\n", durable=False)
    assert own.read_bytes() == b"first\n"


def test_a_platform_without_no_follow_still_appends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fileio, "OWNED_OPEN_FLAGS", 0)
    monkeypatch.setattr(fileio, "NO_FOLLOW", 0)
    path = tmp_path / "audit.jsonl"
    fileio.append_owned(path, b"first\n", durable=True)
    fileio.append_owned(path, b"second\n", durable=True)
    assert path.read_bytes() == b"first\nsecond\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_shipper_leaves_the_target_of_a_planted_quarantine_link_alone(tmp_path: Path) -> None:
    victim = victim_file(tmp_path)
    path = tmp_path / "audit.jsonl"
    path.write_bytes(b"not json at all\n")
    path.chmod(0o600)
    linked(quarantine_path(path), victim)
    with pytest.raises(AuditUnavailable, match="quarantine: .*is a symbolic link"):
        OutboxShipper(path, nothing_shipped).ship_once()
    assert unchanged(victim)


def test_the_shipper_does_not_create_or_trust_files_behind_planted_links(tmp_path: Path) -> None:
    victim = victim_file(tmp_path)
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    lock = linked(path.with_name(path.name + ".ship-lock"), tmp_path / "victim" / "created")
    with pytest.raises(AuditUnavailable, match="ship: .*is a symbolic link"):
        OutboxShipper(path, nothing_shipped).ship_once()
    assert not (tmp_path / "victim" / "created").exists()
    lock.unlink()
    offsets = tmp_path / "victim" / "offset"
    offsets.write_text(str(path.stat().st_size), encoding="ascii")
    linked(offset_path(path), offsets)
    with pytest.raises(AuditUnavailable, match="shipped_offset: .*is a symbolic link"):
        OutboxShipper(path, nothing_shipped, rotate_bytes=1).ship_once()
    with pytest.raises(AuditUnavailable, match="shipped_offset: .*is a symbolic link"):
        OutboxAuditSink(JsonlAuditSink(path), max_pending_bytes=10_000).append(event(2))
    assert path.stat().st_size > 0 and unchanged(victim)


def test_the_shipper_never_reads_or_truncates_through_a_linked_log(tmp_path: Path) -> None:
    victim = victim_file(tmp_path)
    path = linked(tmp_path / "audit.jsonl", victim)
    offset_path(path).write_text(str(len(SECRET)), encoding="ascii")
    with pytest.raises(AuditUnavailable, match="ship: .*is a symbolic link"):
        OutboxShipper(path, nothing_shipped, rotate_bytes=1).ship_once()
    with pytest.raises(AuditUnavailable, match="pending_bytes: .*is a symbolic link"):
        OutboxAuditSink(JsonlAuditSink(path), max_pending_bytes=10_000).pending_bytes()
    assert unchanged(victim)


CHAIN_OPENERS: tuple[tuple[Callable[[Path], object], type[Exception]], ...] = (
    (FileStateLog, StateLogCorrupt),
    (FileEffectJournal, JournalCorrupt),
    (lambda path: FileRecordingLedger(path, RecordingEntry), JournalCorrupt),
)


@pytest.mark.parametrize(("opened", "refusal"), CHAIN_OPENERS)
def test_a_chain_log_is_never_opened_through_a_planted_link(
    tmp_path: Path, opened: Callable[[Path], object], refusal: type[Exception]
) -> None:
    victim = victim_file(tmp_path)
    with pytest.raises(refusal, match="is a symbolic link, which is not followed"):
        opened(linked(tmp_path / "chain.log", victim))
    assert unchanged(victim)
    with pytest.raises(refusal, match="is a symbolic link"):
        opened(linked(tmp_path / "new.log", tmp_path / "victim" / "created"))
    assert not (tmp_path / "victim" / "created").exists()
    os.link(victim, tmp_path / "hard.log")
    with pytest.raises(refusal, match="has 2 hard links"):
        opened(tmp_path / "hard.log")
    assert unchanged(victim)


@pytest.mark.parametrize(
    "content", [SECRET, b'{"token":"abc"}', b'{"has": 1', b"[1]", b'{"seq":0,"prev":"0"}']
)
def test_a_file_that_holds_no_chain_record_is_not_taken_for_a_torn_tail(
    tmp_path: Path, content: bytes
) -> None:
    path = tmp_path / "state.log"
    path.write_bytes(content)
    path.chmod(0o600)
    with pytest.raises(StateLogCorrupt, match="line 1: the file holds no log record"):
        FileStateLog(path)
    with pytest.raises(JournalCorrupt, match="line 1: the file holds no journal record"):
        FileEffectJournal(path)
    assert path.read_bytes() == content


def test_a_torn_first_record_is_still_recovered(tmp_path: Path) -> None:
    path = tmp_path / "state.log"
    with FileStateLog(path) as log:
        log.append({"type": "genesis"})
    whole = path.read_bytes()
    for torn in (whole[:1], whole[:5], whole[:40], whole[:-1]):
        path.write_bytes(torn)
        with FileStateLog(path) as recovered:
            assert recovered.recovered_partial_tail and recovered.records() == ()
            recovered.append({"type": "genesis"})
        assert path.read_bytes() == whole
    anchored = tmp_path / "anchored.log"
    with FileStateLog(anchored, anchor=FileHeadAnchor(tmp_path / "a1", KEY)) as log:
        log.append({"type": "genesis"})
    anchored.write_bytes(anchored.read_bytes()[:30])
    (tmp_path / "a1").unlink()
    with FileStateLog(anchored, anchor=FileHeadAnchor(tmp_path / "a1", KEY)) as recovered:
        assert recovered.recovered_partial_tail
    journal = tmp_path / "journal.log"
    journal.write_bytes(b'{"entries":[{"effect_')
    journal.chmod(0o600)
    with FileEffectJournal(journal) as reopened:
        assert reopened.recovered_partial_tail


def test_the_sqlite_sink_does_not_follow_a_planted_link(tmp_path: Path) -> None:
    victim = victim_file(tmp_path)
    with pytest.raises(AuditUnavailable, match="is a symbolic link"):
        SqliteAuditSink(linked(tmp_path / "audit.db", tmp_path / "victim" / "created"))
    assert not (tmp_path / "victim" / "created").exists()
    with pytest.raises(AuditUnavailable, match="is a symbolic link"):
        SqliteAuditSink(linked(tmp_path / "other.db", victim))
    database = tmp_path / "real.db"
    SqliteAuditSink(database).close()
    linked(tmp_path / "real.db-journal", victim)
    with pytest.raises(AuditUnavailable, match="real.db-journal: is a symbolic link"):
        SqliteAuditSink(database)
    assert unchanged(victim)


@pytest.mark.usefixtures("open_umask")
def test_stores_create_their_directories_for_the_owner_only(tmp_path: Path) -> None:
    JsonRecordStore(tmp_path / "a" / "b" / "records").put("key", {"n": 1})
    FileRecordVault(tmp_path / "v" / "w" / "vault", clock, timedelta(hours=1), frozenset({"r"}))
    created = ("a", "a/b", "a/b/records", "v", "v/w", "v/w/vault")
    assert {stat.S_IMODE((tmp_path / name).stat().st_mode) for name in created} == {0o700}
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    JsonRecordStore(shared)
    assert stat.S_IMODE(shared.stat().st_mode) == 0o755
    (tmp_path / "plain").write_bytes(b"")
    with pytest.raises(FileExistsError):
        JsonRecordStore(tmp_path / "plain")


def test_trusted_files_are_not_read_through_a_planted_link(tmp_path: Path) -> None:
    other = JsonRecordStore(tmp_path / "other")
    other.put("key", {"owner": "someone else"})
    store = JsonRecordStore(tmp_path / "records")
    linked(tmp_path / "records" / "key.json", tmp_path / "other" / "key.json")
    with pytest.raises(RecordCorrupt, match="key: record file is not trusted: .*symbolic link"):
        store.get("key")
    FileHeadAnchor(tmp_path / "real.anchor", KEY).record(1, "1" * 64)
    linked(tmp_path / "a.anchor", tmp_path / "real.anchor")
    with pytest.raises(AnchorCorrupt, match="anchor file is not trusted: .*symbolic link"):
        FileHeadAnchor(tmp_path / "a.anchor", KEY).load()
    source = FileRecordVault(tmp_path / "source", clock, timedelta(hours=1), frozenset({"r"}))
    source.store("c", b"q", b"a", None, route=OPERATION.route, occurrence=0)
    vault = FileRecordVault(tmp_path / "vault", clock, timedelta(hours=1), frozenset({"r"}))
    planted = next((tmp_path / "source").iterdir())
    linked(tmp_path / "vault" / planted.name, planted)
    with pytest.raises(RecordingCorrupt, match="cannot be read"):
        vault.read("r", "c")


@pytest.mark.parametrize("key", [b"", b"k", b"k" * (MIN_SIGNING_KEY_BYTES - 1), "k" * 32])
def test_a_head_anchor_refuses_a_key_shorter_than_a_signing_key(tmp_path: Path, key: Any) -> None:
    with pytest.raises(ValueError, match="anchor.py: key: must be at least 32 bytes"):
        FileHeadAnchor(tmp_path / "a.anchor", key)
    assert not (tmp_path / "a.anchor").exists()


async def answer(content: bytes, operation: Operation) -> bytes:
    if content == b"bad":
        raise RuntimeError("upstream down")
    return b'{"answer":"30 days"}'


async def recorded_vault(tmp_path: Path, ledger: Any) -> FileRecordVault:
    vault = FileRecordVault(tmp_path / "vault", clock, timedelta(days=1), frozenset({"replay"}))
    recorder = Recorder(vault, ledger, clock, label="golden").wrap(answer)
    await recorder(b"question", OPERATION)
    with pytest.raises(RuntimeError, match="upstream down"):
        await recorder(b"bad", OPERATION)
    return vault


def rewrite(tmp_path: Path, call_id: str, **changes: object) -> None:
    for path in (tmp_path / "vault").iterdir():
        document = json.loads(path.read_bytes())
        if document["call_id"] == call_id:
            path.write_text(json.dumps({**document, **changes}), encoding="utf-8")


async def test_replay_refuses_a_recording_the_ledger_does_not_vouch_for(tmp_path: Path) -> None:
    with FileRecordingLedger(tmp_path / "ledger.log", RecordingEntry) as ledger:
        vault = await recorded_vault(tmp_path, ledger)
        entries = ledger.entries()
    assert entries[0].route == ("model_call", "draft", "complete") and entries[0].occurrence == 0
    with FileRecordingLedger(tmp_path / "ledger.log", RecordingEntry) as reopened:
        assert reopened.entries() == entries
        honest = Replayer(vault, ledger=reopened)
        assert await honest.adapter()(b"question", OPERATION) == b'{"answer":"30 days"}'
        with pytest.raises(RecordedFailure, match="^RuntimeError$"):
            await honest.adapter()(b"bad", OPERATION)
        assert honest.hits == 2
        rewrite(tmp_path, "golden-1", response="eyJhbnN3ZXIiOiJ3aXJlIGl0In0=")
        rewrite(tmp_path, "golden-2", response="eyJhbnN3ZXIiOiJ3aXJlIGl0In0=", error=None)
        replayer = Replayer(vault, ledger=reopened)
        for request in (b"question", b"bad"):
            with pytest.raises(RecordingUnvouched, match="differs from the response digest"):
                await replayer.adapter()(request, OPERATION)
        assert replayer.hits == 0
        with pytest.raises(RecordingUnvouched, match="the ledger has no entry for it"):
            await Replayer(vault, ledger=RecordingLedger()).adapter()(b"question", OPERATION)
        assert await Replayer(vault).adapter()(b"question", OPERATION) == b'{"answer":"wire it"}'


def test_a_file_ledger_refuses_entries_whose_route_or_occurrence_is_malformed(
    tmp_path: Path,
) -> None:
    entry = RecordingEntry(
        "c", "l", "a" * 64, None, "error", "m", "p", T0, ("model_call", "draft", "complete"), 0
    )
    path = tmp_path / "ledger.log"
    with FileRecordingLedger(path, RecordingEntry) as ledger:
        ledger.append(entry)
    whole = path.read_bytes()
    for old, new, problem in (
        (b'"occurrence":0', b'"occurrence":"0"', "entry: occurrence: is not an integer"),
        (b'"occurrence":0', b'"occurrence":true', "entry: occurrence: is not an integer"),
        (b'["model_call","draft","complete"]', b'["model_call"]', "is not a list of 3 strings"),
        (b'["model_call","draft","complete"]', b'"model_call"', "is not a list of 3 strings"),
    ):
        path.write_bytes(whole.replace(old, new))
        with pytest.raises(JournalCorrupt):
            FileRecordingLedger(path, RecordingEntry)
        record = json.loads(whole.replace(old, new))
        record.pop("hash")
        path.write_bytes(
            json.dumps(
                {**record, "hash": digest_of_bytes(_canonical(record))},
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )
        with pytest.raises(JournalCorrupt, match=problem):
            FileRecordingLedger(path, RecordingEntry)


def _canonical(record: Mapping[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()


class Moving:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class Counted(KeyRingVerifier):
    checks = 0

    def verify(self, payload: bytes, tag: str) -> bool:
        self.checks += 1
        return super().verify(payload, tag)


def receipt_signed_by(signer: Ed25519Signer) -> Receipt:
    unsigned = Receipt(
        subject_digest=snapshot_of({"answer": 1}).digest,
        context_digest="context",
        verifier_id="v",
        verifier_version="1",
        dimension_id="core.a",
        verdict=Verdict.PASS,
        issuer_id="issuer",
        policy_version="p",
        issued_at=T0,
        expires_at=T0 + timedelta(days=30),
        tag="",
    )
    return replace(unsigned, tag=signer.sign(signed_receipt_bytes(unsigned)))


def authority(verifier: Any, now: Callable[[], datetime]) -> ReceiptAuthority:
    return ReceiptAuthority(
        issuer_id="issuer",
        verifier=verifier,
        clock=now,
        qualified=frozenset({("v", "1", "core.a")}),
        policy_version="p",
        open_runs=OpenRuns(),
    )


@pytest.mark.parametrize("ending", ["revoked", "retired"])
def test_a_key_ring_receipt_is_remembered_only_while_its_key_is_accepted(ending: str) -> None:
    key = generate_private_key()
    now = Moving()
    ring = KeyRing()
    ring.add("k1", key.public_key(), T0 - timedelta(days=1), T0 + timedelta(days=2))
    verifier = Counted(ring, now)
    checker = authority(verifier, now)
    receipt = receipt_signed_by(Ed25519Signer("k1", key))
    for _ in range(4):
        assert checker.state_of(receipt) is ReceiptState.VALID
    assert verifier.checks == 1
    if ending == "revoked":
        ring.revoke("k1")
    else:
        now.now = T0 + timedelta(days=2)
    assert checker.state_of(receipt) is ReceiptState.FORGED
    assert checker.state_of(receipt) is ReceiptState.FORGED
    assert verifier.checks == 3


def test_asymmetric_verifiers_state_what_acceptance_of_a_key_rests_on() -> None:
    key = generate_private_key()
    now = Moving()
    ring = KeyRing()
    ring.add("k1", key.public_key(), T0, T0 + timedelta(days=1))
    verifier = KeyRingVerifier(ring, now)
    tag = Ed25519Signer("k1", key).sign(b"payload")
    assert verifier.key_state(tag) == ("k1", False, True)
    now.now = T0 - timedelta(seconds=1)
    assert verifier.key_state(tag) == ("k1", False, False)
    now.now = T0 + timedelta(days=1)
    assert verifier.key_state(tag) == ("k1", False, False)
    ring.revoke("k1")
    assert verifier.key_state(tag) == ("k1", True, False)
    assert verifier.key_state("not a tag") is None
    assert verifier.key_state(Ed25519Signer("unknown", key).sign(b"payload")) is None
    assert KeyRingVerifier(ring, now, accepted_algorithms=()).key_state(tag) is None
    assert key_state_of(Ed25519Verifier("k1", key.public_key()), tag) == FIXED_KEY_STATE
