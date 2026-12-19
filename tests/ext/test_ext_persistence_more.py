import fcntl
import json
import os
import stat
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tystio.agent.ext.storage import chainlog
from tystio.agent.ext.storage.anchor import FileHeadAnchor
from tystio.agent.ext.storage.chainlog import GENESIS_HASH, Anchor, AnchorStatus
from tystio.agent.ext.storage.entries import checked_entry_fields
from tystio.agent.ext.storage.errors import (
    AnchorCorrupt,
    AnchorMismatch,
    AnchorMissing,
    AnchorRegression,
    JournalClosed,
    JournalCorrupt,
    JournalLocked,
    TailTruncated,
    TailUnauthenticated,
)
from tystio.agent.ext.storage.journal import FileEffectJournal, decode_meta, encode_meta
from tystio.agent.ext.storage.ledger import FileRecordingLedger
from tystio.agent.ext.storage.records import InvalidRecordKey, JsonRecordStore, RecordCorrupt
from tystio.agent.ext.storage.state_log import (
    FileStateLog,
    StateLogClosed,
    StateLogCorrupt,
    StateLogError,
    StateLogFailed,
    StateLogLocked,
)
from tystio.agent.kernel.digest import canonical_json, digest_of_bytes
from tystio.agent.kernel.effects.errors import IllegalTransition
from tystio.agent.kernel.effects.state import EffectState, RecoveryMode
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.ports.journal import EffectMeta

KEY = b"k" * 32
META = EffectMeta((OperationKind.TOOL_CALL, "crm", "update"), "a" * 64, RecoveryMode.STATUS_LOOKUP)
S = EffectState


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def chain_lines(bodies: list[dict[str, Any]]) -> bytes:
    lines: list[bytes] = []
    previous = GENESIS_HASH
    for sequence, fields in enumerate(bodies):
        body = {"seq": sequence, "prev": previous, **fields}
        record_hash = digest_of_bytes(canonical_json(body).encode("utf-8"))
        lines.append((canonical_json({**body, "hash": record_hash}) + "\n").encode())
        previous = record_hash
    return b"".join(lines)


def write_log(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    path.chmod(0o600)
    return path


def begin_body(
    effect_id: object = "e1", state: str = "intent_recorded", meta: object = None
) -> dict[str, Any]:
    return {
        "kind": "begin",
        "effect_id": effect_id,
        "state": state,
        "meta": encode_meta(META) if meta is None else meta,
    }


class MemoryAnchor:
    def __init__(self) -> None:
        self.current: Anchor | None = None
        self.fail = False

    def load(self) -> Anchor | None:
        return self.current

    def record(self, sequence: int, head_hash: str) -> None:
        if self.fail:
            raise OSError("anchor store down")
        self.current = Anchor(sequence, head_hash)


class FailingKeyedAnchor(FileHeadAnchor):
    def __init__(self, path: Path) -> None:
        super().__init__(path, KEY)
        self.fail = False

    def record(self, sequence: int, head_hash: str) -> None:
        if self.fail:
            raise OSError("anchor store down")
        super().record(sequence, head_hash)


class Counter:
    def __init__(self, value: int = 0) -> None:
        self.value = value

    def current(self) -> int:
        return self.value

    def advance_to(self, value: int) -> None:
        self.value = value


def test_journal_persists_effects_and_restores_them(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    with FileEffectJournal(path) as journal:
        assert journal.path == path
        assert journal.anchor_status is AnchorStatus.DISABLED
        journal.begin("e1", META)
        journal.append("e1", S.AUTHORIZED)
        journal.append("e1", S.DISPATCHED)
        journal.begin("e2", META)
        journal.append("e2", S.ABANDONED)
    assert mode_of(path) == 0o600
    records = [json.loads(line) for line in path.read_bytes().splitlines()]
    assert [r["seq"] for r in records] == [0, 1, 2, 3, 4]
    assert records[0]["prev"] == GENESIS_HASH
    assert records[1]["prev"] == records[0]["hash"]
    assert records[0]["meta"] == {
        "route": ["tool_call", "crm", "update"],
        "payload_digest": "a" * 64,
        "recovery": "status_lookup",
    }
    with FileEffectJournal(path) as reopened:
        assert reopened.history("e1") == (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED)
        assert reopened.state_of("e2") is S.ABANDONED
        assert reopened.state_of("nope") is None
        assert reopened.meta_of("e1") == META
        assert reopened.unfinished() == ("e1",)
        assert reopened.recovered_partial_tail is False


def test_illegal_transitions_are_refused_before_they_are_written(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    with FileEffectJournal(path) as journal:
        journal.begin("e1", META)
        size = path.stat().st_size
        with pytest.raises(IllegalTransition, match="cannot go from intent_recorded to confirmed"):
            journal.append("e1", S.CONFIRMED)
        with pytest.raises(IllegalTransition, match="already has a record"):
            journal.begin("e1", META)
        with pytest.raises(KeyError):
            journal.append("ghost", S.AUTHORIZED)
        assert path.stat().st_size == size


def test_closed_locked_and_exposed_journals(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    journal = FileEffectJournal(path)
    with pytest.raises(JournalLocked, match="journal is already open elsewhere"):
        FileEffectJournal(path)
    journal.close()
    journal.close()
    with pytest.raises(JournalClosed, match="journal is closed"):
        journal.begin("e1", META)
    with pytest.raises(JournalClosed):
        journal.append("e1", S.AUTHORIZED)
    path.chmod(0o640)
    with pytest.raises(JournalCorrupt, match="open to group or others"):
        FileEffectJournal(path)
    with pytest.raises(ValueError, match="require_anchor needs an anchor"):
        FileEffectJournal(tmp_path / "other.log", require_anchor=True)


def test_a_torn_tail_is_recovered_and_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "journal.log"
    with FileEffectJournal(path) as journal:
        journal.begin("e1", META)
    with path.open("ab") as handle:
        handle.write(b'{"seq":1,"pre')
    with FileEffectJournal(path) as recovered:
        assert recovered.recovered_partial_tail is True
        assert recovered.history("e1") == (S.INTENT_RECORDED,)
        recovered.append("e1", S.AUTHORIZED)
    assert b'"pre\n' not in path.read_bytes()
    with FileEffectJournal(path) as clean:
        assert clean.recovered_partial_tail is False
        assert clean.history("e1") == (S.INTENT_RECORDED, S.AUTHORIZED)


def _corrupt_cases() -> list[tuple[bytes, str]]:
    good = chain_lines([begin_body()])
    record = json.loads(good)
    wrong_hash = dict(record, hash="f" * 64)
    reordered = dict(record, seq=1)
    broken_prev = dict(record, prev="1" * 64)
    extra = dict(record, extra=1)
    authed = dict(record, auth="x")
    bad_meta_cases = [
        {"route": ["tool_call", "r", "a"], "payload_digest": "d"},
        {"route": ["tool_call", "r"], "payload_digest": "d", "recovery": "none"},
        {"route": ["tool_call", "r", "a"], "payload_digest": 1, "recovery": "none"},
        {"route": ["tool_call", "r", "a"], "payload_digest": "d", "recovery": "retry"},
        {"route": ["nope", "r", "a"], "payload_digest": "d", "recovery": "none"},
    ]
    cases: list[tuple[bytes, str]] = [
        (b"not json\n", "line 1: line is not valid JSON"),
        (b"[1]\n", "record has unexpected fields"),
        (canonical_json(extra).encode() + b"\n", "record has unexpected fields"),
        (canonical_json(reordered).encode() + b"\n", "sequence number is out of order"),
        (canonical_json(broken_prev).encode() + b"\n", "hash chain is broken"),
        (canonical_json(wrong_hash).encode() + b"\n", "record hash does not match its content"),
        (canonical_json(authed).encode() + b"\n", "no anchor key is configured"),
        (chain_lines([begin_body(state="authorized")]), "begin: must record the intent state"),
        (chain_lines([begin_body(effect_id=7)]), "effect_id: is not a string"),
        (chain_lines([dict(begin_body(), kind="delete")]), "kind: unknown record kind"),
        (
            chain_lines([begin_body(), dict(begin_body(), kind="append", state="authorized")]),
            "append: must not carry meta",
        ),
        (
            chain_lines(
                [begin_body(), dict(begin_body(), kind="append", state="confirmed", meta=None)]
            ),
            "line 2: record is not applicable",
        ),
        (chain_lines([begin_body(meta=[1])]), "meta: has unexpected fields"),
    ]
    cases.extend(
        (chain_lines([begin_body(meta=m)]), "record is not applicable") for m in bad_meta_cases
    )
    return cases


@pytest.mark.parametrize(("data", "message"), _corrupt_cases())
def test_corrupt_journal_lines_are_refused(tmp_path: Path, data: bytes, message: str) -> None:
    path = write_log(tmp_path / "journal.log", data)
    with pytest.raises(JournalCorrupt, match=message):
        FileEffectJournal(path)
    FileEffectJournal(tmp_path / "fresh.log").close()


def test_decode_meta_round_trip_and_messages() -> None:
    assert decode_meta(encode_meta(META)) == META
    with pytest.raises(ValueError, match="meta: route is not three strings"):
        decode_meta({"route": [1, 2, 3], "payload_digest": "d", "recovery": "none"})
    with pytest.raises(ValueError, match="meta: recovery mode 'x' is not supported"):
        decode_meta({"route": ["invoke", "r", "a"], "payload_digest": "d", "recovery": "x"})


def anchored(tmp_path: Path, name: str = "j", **options: Any) -> FileEffectJournal:
    return FileEffectJournal(
        tmp_path / f"{name}.log", FileHeadAnchor(tmp_path / f"{name}.anchor", KEY), **options
    )


def test_anchored_journal_tracks_the_head_and_reverifies(tmp_path: Path) -> None:
    with anchored(tmp_path, require_anchor=True) as journal:
        assert journal.anchor_status is AnchorStatus.VERIFIED
        journal.begin("e1", META)
        journal.append("e1", S.AUTHORIZED)
    anchor_doc = json.loads((tmp_path / "j.anchor").read_bytes())
    assert set(anchor_doc) == {"sequence", "head_hash", "previous_mac", "mac"}
    assert anchor_doc["sequence"] == 2
    last = json.loads((tmp_path / "j.log").read_bytes().splitlines()[-1])
    assert anchor_doc["head_hash"] == last["hash"]
    assert "auth" in last
    assert mode_of(tmp_path / "j.anchor") == 0o600
    with anchored(tmp_path) as reopened:
        assert reopened.anchor_status is AnchorStatus.VERIFIED
        assert reopened.state_of("e1") is S.AUTHORIZED


def test_a_log_rolled_back_behind_its_anchor_is_truncated(tmp_path: Path) -> None:
    with anchored(tmp_path) as journal:
        journal.begin("e1", META)
    snapshot = (tmp_path / "j.log").read_bytes()
    with anchored(tmp_path) as journal:
        journal.append("e1", S.AUTHORIZED)
    write_log(tmp_path / "j.log", snapshot)
    with pytest.raises(TailTruncated, match="1 records found but the anchor vouches for 2"):
        anchored(tmp_path)


def test_a_swapped_log_mismatches_its_anchor(tmp_path: Path) -> None:
    with anchored(tmp_path, "a") as first:
        first.begin("e1", META)
    with anchored(tmp_path, "b") as second:
        second.begin("other", META)
    write_log(tmp_path / "a.log", (tmp_path / "b.log").read_bytes())
    with pytest.raises(AnchorMismatch, match="head hash at record 1 differs from the anchor"):
        anchored(tmp_path, "a")


def test_records_ahead_of_the_anchor(tmp_path: Path) -> None:
    with anchored(tmp_path) as journal:
        journal.begin("e1", META)
    old_anchor = (tmp_path / "j.anchor").read_bytes()
    with anchored(tmp_path) as journal:
        journal.append("e1", S.AUTHORIZED)
    (tmp_path / "j.anchor").write_bytes(old_anchor)
    with anchored(tmp_path) as caught_up:
        assert caught_up.anchor_status is AnchorStatus.CAUGHT_UP
    assert json.loads((tmp_path / "j.anchor").read_bytes())["sequence"] == 2
    old_anchor = (tmp_path / "j.anchor").read_bytes()
    with anchored(tmp_path) as journal:
        journal.append("e1", S.DISPATCHED)
        journal.append("e1", S.CONFIRMED)
    (tmp_path / "j.anchor").write_bytes(old_anchor)
    with pytest.raises(AnchorMismatch, match="2 records are ahead of the anchor, at most 1"):
        anchored(tmp_path)


def test_unauthenticated_records_are_refused(tmp_path: Path) -> None:
    with anchored(tmp_path) as journal:
        journal.begin("e1", META)
    old_anchor = (tmp_path / "j.anchor").read_bytes()
    with anchored(tmp_path) as journal:
        journal.append("e1", S.AUTHORIZED)
    (tmp_path / "j.anchor").write_bytes(old_anchor)
    lines = (tmp_path / "j.log").read_bytes().splitlines()
    tampered = json.loads(lines[1])
    tampered["auth"] = "0" * 64
    write_log(tmp_path / "j.log", lines[0] + b"\n" + canonical_json(tampered).encode() + b"\n")
    with pytest.raises(TailUnauthenticated, match="record 2 ahead of the anchor"):
        anchored(tmp_path)
    first = json.loads(lines[0])
    first["auth"] = "0" * 64
    write_log(tmp_path / "j.log", canonical_json(first).encode() + b"\n")
    with pytest.raises(JournalCorrupt, match="record authenticator does not verify"):
        anchored(tmp_path)
    del first["auth"]
    write_log(tmp_path / "j.log", canonical_json(first).encode() + b"\n")
    with pytest.raises(JournalCorrupt, match="predates authenticated records"):
        anchored(tmp_path)


def test_plain_anchor_adopts_unanchored_records_unless_required(tmp_path: Path) -> None:
    path = tmp_path / "j.log"
    with FileEffectJournal(path) as journal:
        journal.begin("e1", META)
    anchor = MemoryAnchor()
    with pytest.raises(AnchorMissing, match="1 records found but no anchor exists"):
        FileEffectJournal(path, anchor, require_anchor=True)
    with FileEffectJournal(path, anchor) as adopted:
        assert adopted.anchor_status is AnchorStatus.INITIALIZED
    assert anchor.current is not None and anchor.current.sequence == 1


def test_a_failed_anchor_write_closes_the_journal(tmp_path: Path) -> None:
    anchor = MemoryAnchor()
    journal = FileEffectJournal(tmp_path / "j.log", anchor)
    anchor.fail = True
    with pytest.raises(OSError, match="anchor store down"):
        journal.begin("e1", META)
    with pytest.raises(JournalClosed):
        journal.append("e1", S.AUTHORIZED)
    journal.close()


def test_file_head_anchor_validation(tmp_path: Path) -> None:
    path = tmp_path / "a.anchor"
    anchor = FileHeadAnchor(path, KEY)
    with pytest.raises(ValueError, match="sequence is not an integer"):
        anchor.record(True, "0" * 64)
    with pytest.raises(ValueError, match="head hash is not lowercase sha256 hex"):
        anchor.record(1, "A" * 64)
    with pytest.raises(ValueError, match="sequence is negative"):
        anchor.record(-1, "0" * 64)
    anchor.record(3, "1" * 64)
    assert anchor.load() == Anchor(3, "1" * 64)
    with pytest.raises(AnchorRegression, match="sequence 3 does not exceed 3"):
        anchor.record(3, "2" * 64)
    FileHeadAnchor(path, KEY).record(4, "2" * 64)
    with pytest.raises(AnchorCorrupt, match="anchor file changed since it was last read"):
        anchor.record(5, "3" * 64)
    with pytest.raises(AnchorCorrupt, match="anchor mac does not verify"):
        FileHeadAnchor(path, b"o" * 32).load()
    with pytest.raises(AnchorCorrupt, match="anchor mac does not verify"):
        FileHeadAnchor(path, KEY, domain="other").load()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\xff", "anchor is not valid JSON"),
        (b"[]", "anchor has unexpected fields"),
        (b'{"sequence": 1}', "anchor has unexpected fields"),
        (
            b'{"sequence": -1, "head_hash": "", "previous_mac": "", "mac": ""}',
            "not a non-negative integer",
        ),
        (
            b'{"sequence": true, "head_hash": "", "previous_mac": "", "mac": ""}',
            "not a non-negative integer",
        ),
        (b'{"sequence": 1, "head_hash": 1, "previous_mac": "", "mac": ""}', "not strings"),
    ],
)
def test_corrupt_anchor_files(tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "a.anchor"
    path.write_bytes(content)
    with pytest.raises(AnchorCorrupt, match=message):
        FileHeadAnchor(path, KEY).load()


def test_monotonic_counter_detects_anchor_rollback(tmp_path: Path) -> None:
    path = tmp_path / "a.anchor"
    counter = Counter()
    anchor = FileHeadAnchor(path, KEY, counter=counter)
    anchor.record(0, GENESIS_HASH)
    assert counter.value == 0
    anchor.record(2, "1" * 64)
    assert counter.value == 2
    saved = path.read_bytes()
    anchor.record(5, "2" * 64)
    path.write_bytes(saved)
    with pytest.raises(
        AnchorRegression, match="anchor sequence 2 is behind the external counter 5"
    ):
        FileHeadAnchor(path, KEY, counter=counter).load()
    path.unlink()
    with pytest.raises(AnchorRegression, match="anchor sequence 0 is behind"):
        FileHeadAnchor(path, KEY, counter=counter).load()


def test_record_authenticators_are_keyed_and_domain_separated(tmp_path: Path) -> None:
    anchor = FileHeadAnchor(tmp_path / "a", KEY)
    tag = anchor.authenticate_record(1, GENESIS_HASH, "1" * 64)
    assert anchor.record_is_authentic(1, GENESIS_HASH, "1" * 64, tag)
    assert not anchor.record_is_authentic(2, GENESIS_HASH, "1" * 64, tag)
    assert not FileHeadAnchor(tmp_path / "a", KEY, domain="x").record_is_authentic(
        1, GENESIS_HASH, "1" * 64, tag
    )


@dataclass(frozen=True)
class Entry:
    name: str
    note: str | None
    at: datetime


@dataclass(frozen=True)
class BadEntry:
    count: float


def test_recording_ledger_round_trips_entries(tmp_path: Path) -> None:
    path = tmp_path / "ledger.log"
    first = Entry("a", None, datetime(2026, 1, 1, tzinfo=UTC))
    second = Entry("b", "note", datetime(2026, 1, 2, tzinfo=UTC))
    with FileRecordingLedger(path, Entry) as ledger:
        ledger.append(first)
        ledger.append(second)
        assert ledger.entries() == (first, second)
    raw = json.loads(path.read_bytes().splitlines()[0])["entry"]
    assert raw == {"name": "a", "note": None, "at": "2026-01-01T00:00:00+00:00"}
    with FileRecordingLedger(path, Entry) as reopened:
        assert reopened.entries() == (first, second)
    reopened_closed = FileRecordingLedger(path, Entry)
    reopened_closed.close()
    with pytest.raises(JournalClosed, match="ledger is closed"):
        reopened_closed.append(first)


def test_recording_ledger_rejects_bad_types_and_entries(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="entry type is not a dataclass"):
        checked_entry_fields(int)
    with pytest.raises(TypeError, match=r"BadEntry.count: entry field must be str"):
        FileRecordingLedger(tmp_path / "x.log", BadEntry)
    assert checked_entry_fields(Entry) == {"name": str, "note": str | None, "at": datetime}
    path = write_log(tmp_path / "l.log", chain_lines([{"entry": {"name": "a"}}]))
    with pytest.raises(JournalCorrupt, match="entry: has unexpected fields"):
        FileRecordingLedger(path, Entry)
    write_log(path, chain_lines([{"entry": {"name": None, "note": None, "at": "2026-01-01"}}]))
    with pytest.raises(JournalCorrupt, match="entry: name: is not a string"):
        FileRecordingLedger(path, Entry)
    write_log(path, chain_lines([{"entry": {"name": "a", "note": None, "at": "never"}}]))
    with pytest.raises(JournalCorrupt, match="record is not applicable"):
        FileRecordingLedger(path, Entry)


def test_record_store_round_trip_and_keys(tmp_path: Path) -> None:
    store = JsonRecordStore(tmp_path / "records" / "nested")
    assert store.directory == tmp_path / "records" / "nested"
    assert store.get("missing") is None
    store.put("b-1", {"x": 1})
    store.put("a.2", {"y": [1, 2]})
    store.put("b-1", {"x": 2})
    assert store.get("b-1") == {"x": 2}
    assert store.keys() == ("a.2", "b-1")
    path = store.directory / "b-1.json"
    assert mode_of(path) == 0o600
    document = json.loads(path.read_bytes())
    assert document["content_digest"] == digest_of_bytes(b'{"x":2}')
    (store.directory / "ignored.txt").write_text("x")
    for unsafe in (".hidden.json", "a b.json", "a..b.json", "-lead.json"):
        (store.directory / unsafe).write_text("{}")
    assert store.keys() == ("a.2", "b-1")


@pytest.mark.parametrize("key", ["", "../etc", "a/b", ".hidden", "a..b", "x" * 129, "-lead"])
def test_record_store_refuses_unsafe_keys(tmp_path: Path, key: str) -> None:
    store = JsonRecordStore(tmp_path)
    with pytest.raises(InvalidRecordKey, match="key is not a safe record name"):
        store.put(key, {})
    with pytest.raises(InvalidRecordKey):
        store.get(key)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\xff", "record is not valid JSON"),
        (b'{"value": {}}', "record has unexpected fields"),
        (b'{"content_digest": "x", "value": [1]}', "record value is not an object"),
        (b'{"content_digest": "x", "value": {"a": 1}}', "content digest mismatch"),
    ],
)
def test_record_store_detects_corruption(tmp_path: Path, content: bytes, message: str) -> None:
    store = JsonRecordStore(tmp_path)
    (tmp_path / "k.json").write_bytes(content)
    with pytest.raises(RecordCorrupt, match=f"k: {message}"):
        store.get("k")


def test_state_log_round_trip_and_anchor(tmp_path: Path) -> None:
    path = tmp_path / "state.log"
    anchor_path = tmp_path / "state.anchor"
    with FileStateLog(path, anchor=FileHeadAnchor(anchor_path, KEY)) as log:
        assert log.anchored is True
        log.append({"type": "a", "n": 1})
        log.append({"type": "b", "n": 2})
    with FileStateLog(path, anchor=FileHeadAnchor(anchor_path, KEY)) as reopened:
        assert reopened.records() == ({"type": "a", "n": 1}, {"type": "b", "n": 2})
    with FileStateLog(tmp_path / "plain.log") as plain:
        assert plain.anchored is False
    with FileStateLog(path, anchor=FileHeadAnchor(anchor_path, KEY)) as log:
        log.append({"type": "c"})
    write_log(path, b"".join(path.read_bytes().splitlines(keepends=True)[:2]))
    with pytest.raises(StateLogCorrupt, match="log is shorter than its anchor"):
        FileStateLog(path, anchor=FileHeadAnchor(anchor_path, KEY))


def test_state_log_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "state.log"
    log = FileStateLog(path)
    with pytest.raises(StateLogLocked):
        FileStateLog(path)
    with pytest.raises(StateLogError, match="record is not encodable"):
        log.append({"x": float("nan")})
    with pytest.raises(StateLogError, match="record is not encodable"):
        log.append({"x": object()})
    assert log.records() == ()

    def failing_write(line: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(log, "_write_durably", failing_write)
    with pytest.raises(StateLogFailed, match="write failed"):
        log.append({"x": 1})
    with pytest.raises(StateLogFailed, match="an earlier write failed"):
        log.append({"x": 2})
    log.close()
    with pytest.raises(StateLogClosed, match="log is closed"):
        log.append({"x": 3})
    write_log(path, chain_lines([{"record": [1]}]))
    with pytest.raises(StateLogCorrupt, match="record is not an object"):
        FileStateLog(path)


def test_state_log_anchor_failure_marks_the_log_failed(tmp_path: Path) -> None:
    anchor = MemoryAnchor()
    log = FileStateLog(tmp_path / "state.log", anchor=anchor)
    anchor.fail = True
    with pytest.raises(StateLogFailed, match="write failed"):
        log.append({"x": 1})
    assert log.records() == ({"x": 1},)
    with pytest.raises(StateLogFailed, match="an earlier write failed"):
        log.append({"x": 2})
    log.close()


def test_writes_from_several_threads_keep_one_valid_chain(tmp_path: Path) -> None:
    from tystio.agent.ports.journal import JournalWrite

    path = tmp_path / "journal.jsonl"
    journal = FileEffectJournal(path)
    start = threading.Barrier(4)

    def write(worker: int) -> None:
        start.wait()
        for index in range(50):
            effect_id = f"w{worker}-{index}"
            if worker % 2:
                journal.write_many([JournalWrite(effect_id, EffectState.INTENT_RECORDED, META)])
            else:
                journal.begin(effect_id, META)
            journal.append(effect_id, EffectState.ABANDONED)

    threads = [threading.Thread(target=write, args=(worker,)) for worker in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    journal.close()
    reopened = FileEffectJournal(path)
    assert reopened.unfinished() == ()
    assert reopened.state_of("w3-49") is EffectState.ABANDONED
    reopened.close()


def test_a_replaced_file_is_followed_by_a_directory_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tystio.agent.ext import fileio

    synced: list[Path] = []
    monkeypatch.setattr(fileio, "fsync_directory", synced.append)
    target = tmp_path / "offset"
    fileio.replace_file(target, b"42", ".tmp-")
    assert target.read_bytes() == b"42"
    assert synced == [tmp_path]


def test_concurrent_state_log_appends_keep_the_chain_readable(tmp_path: Path) -> None:
    import threading

    path = tmp_path / "state.log"
    log = FileStateLog(path)
    writers, each = 8, 40

    def write(writer: int) -> None:
        for number in range(each):
            log.append({"type": "x", "writer": writer, "n": number})

    threads = [threading.Thread(target=write, args=(writer,)) for writer in range(writers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    log.close()
    with FileStateLog(path) as reopened:
        records = reopened.records()
    assert len(records) == writers * each
    assert sorted((r["writer"], r["n"]) for r in records) == [
        (writer, number) for writer in range(writers) for number in range(each)
    ]


def test_a_trailing_newline_does_not_pass_as_a_record_key_or_a_head_hash(tmp_path: Path) -> None:
    store = JsonRecordStore(tmp_path / "records")
    with pytest.raises(InvalidRecordKey, match="key is not a safe record name"):
        store.put("run-1\n", {"a": 1})
    with pytest.raises(InvalidRecordKey, match="key is not a safe record name"):
        store.get("run-1\n")
    assert store.keys() == ()
    anchor = FileHeadAnchor(tmp_path / "anchor", b"k" * 32)
    with pytest.raises(ValueError, match="head hash is not lowercase sha256 hex"):
        anchor.record(1, "a" * 64 + "\n")
    assert anchor.load() is None


def settle_calls(journal: FileEffectJournal, run_key: str = "run1") -> None:
    for number, last in ((1, S.CONFIRMED), (2, None), (3, S.FAILED)):
        effect_id = f"c:{run_key}:parse:{number}"
        journal.begin(effect_id, META)
        journal.append(effect_id, S.AUTHORIZED)
        journal.append(effect_id, S.DISPATCHED)
        if last is not None:
            journal.append(effect_id, last)


def test_a_file_journal_forgets_settled_calls_in_memory_and_the_file_keeps_them(
    tmp_path: Path,
) -> None:
    path = tmp_path / "effects.journal"
    journal = FileEffectJournal(path)
    settle_calls(journal)
    lines = path.read_bytes().count(b"\n")
    assert journal.discard_settled_calls("run1") == 2
    assert journal.state_of("c:run1:parse:1") is None
    assert journal.state_of("c:run1:parse:2") is S.DISPATCHED
    assert path.read_bytes().count(b"\n") == lines
    journal.close()
    archived = path.read_bytes()
    reopened = FileEffectJournal(path)
    assert reopened.compacted_on_open == 2
    assert reopened.state_of("c:run1:parse:1") is None
    assert reopened.state_of("c:run1:parse:3") is None
    assert reopened.history("c:run1:parse:2") == (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED)
    assert path.read_bytes().count(b"\n") == 1
    assert (tmp_path / f"effects.journal.{lines}.archive").read_bytes() == archived
    reopened.append("c:run1:parse:2", S.CONFIRMED)
    reopened.close()
    with FileEffectJournal(path) as again:
        assert again.compacted_on_open == 1
        assert again.unfinished() == ()
    assert path.read_bytes().count(b"\n") == 1


def test_a_file_journal_compacts_settled_calls_of_ended_runs_on_open(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    journal = FileEffectJournal(path)
    settle_calls(journal)
    lines = path.read_bytes().count(b"\n")
    journal.close()
    archived = path.read_bytes()
    reopened = FileEffectJournal(path)
    assert reopened.compacted_on_open == 2
    assert reopened.state_of("c:run1:parse:1") is None
    assert reopened.state_of("c:run1:parse:3") is None
    assert reopened.history("c:run1:parse:2") == (S.INTENT_RECORDED, S.AUTHORIZED, S.DISPATCHED)
    assert path.read_bytes().count(b"\n") == 1
    assert (tmp_path / f"effects.journal.{lines}.archive").read_bytes() == archived
    reopened.append("c:run1:parse:2", S.CONFIRMED)
    reopened.close()
    with FileEffectJournal(path) as again:
        assert again.compacted_on_open == 1
        assert again.unfinished() == ()
    assert path.read_bytes().count(b"\n") == 1


def test_compacting_keeps_stable_calls_and_other_effects(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal)
        settle_calls(journal, "=run%3A1")
        journal.begin("g:pay.charge:x", META)
        journal.append("g:pay.charge:x", S.AUTHORIZED)
    with FileEffectJournal(path) as reopened:
        assert reopened.compacted_on_open == 2
        assert reopened.state_of("c:=run%3A1:parse:1") is S.CONFIRMED
        assert reopened.state_of("c:=run%3A1:parse:3") is S.FAILED
        assert reopened.state_of("g:pay.charge:x") is S.AUTHORIZED
        assert reopened.state_of("c:run1:parse:2") is S.DISPATCHED


def test_a_journal_with_nothing_to_drop_is_left_as_it_is(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal, "=stable")
    before = path.read_bytes()
    with FileEffectJournal(path) as reopened:
        assert reopened.compacted_on_open == 0
    assert path.read_bytes() == before
    assert list(tmp_path.glob("*.archive")) == []


def test_an_archive_left_by_a_stopped_compaction_is_dropped_on_open(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal, "=stable")
    leftover = tmp_path / "effects.journal.7.archive"
    os.link(path, leftover)
    with FileEffectJournal(path) as reopened:
        assert reopened.compacted_on_open == 0
    assert not leftover.exists()


def test_an_archive_of_a_compaction_still_running_elsewhere_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal, "=stable")
    compacting = tmp_path / "effects.journal.7.archive"
    holder = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(holder, fcntl.LOCK_EX)
        os.link(path, compacting)
        with pytest.raises(JournalLocked, match="journal is already open elsewhere"):
            FileEffectJournal(path)
        assert compacting.exists()
    finally:
        os.close(holder)


def test_an_anchored_journal_compacts_and_keeps_its_anchor_moving(tmp_path: Path) -> None:
    with anchored(tmp_path, require_anchor=True) as journal:
        settle_calls(journal)
    lines = (tmp_path / "j.log").read_bytes().count(b"\n")
    before = (tmp_path / "j.anchor").read_bytes()
    with anchored(tmp_path, require_anchor=True) as reopened:
        assert reopened.compacted_on_open == 2
        reopened.append("c:run1:parse:2", S.FAILED)
    snapshot = json.loads((tmp_path / "j.log").read_bytes().splitlines()[0])
    assert snapshot["kind"] == "snapshot"
    assert snapshot["seq"] == lines
    assert "auth" in snapshot
    assert json.loads((tmp_path / "j.anchor").read_bytes())["sequence"] == lines + 2
    with anchored(tmp_path, require_anchor=True) as again:
        assert again.anchor_status is AnchorStatus.VERIFIED
        assert again.compacted_on_open == 1
    (tmp_path / "j.anchor").write_bytes(before)
    with pytest.raises(AnchorMismatch, match=f"head hash at record {lines} differs"):
        anchored(tmp_path)


def test_a_crash_before_the_anchor_moves_is_caught_up(tmp_path: Path) -> None:
    with anchored(tmp_path) as journal:
        settle_calls(journal)
    before = (tmp_path / "j.anchor").read_bytes()
    with anchored(tmp_path) as reopened:
        assert reopened.compacted_on_open == 2
    (tmp_path / "j.anchor").write_bytes(before)
    with anchored(tmp_path) as recovered:
        assert recovered.anchor_status is AnchorStatus.CAUGHT_UP
        assert recovered.state_of("c:run1:parse:2") is S.DISPATCHED


def test_a_snapshot_after_the_first_line_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal)
    FileEffectJournal(path).close()
    first = json.loads(path.read_bytes().splitlines()[0])
    body = {k: v for k, v in first.items() if k != "hash"}
    body.update(seq=first["seq"] + 1, prev=first["hash"])
    second = {**body, "hash": digest_of_bytes(canonical_json(body).encode())}
    with path.open("ab") as log:
        log.write((canonical_json(second) + "\n").encode())
    with pytest.raises(JournalCorrupt, match="line 2: .*snapshot: may only open the file"):
        FileEffectJournal(path)


def test_a_snapshot_that_names_no_chain_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "effects.journal"
    body = {"seq": 0, "prev": GENESIS_HASH, "kind": "snapshot", "entries": [], "prev_auth": "x"}
    record = {**body, "hash": digest_of_bytes(canonical_json(body).encode())}
    write_log(path, (canonical_json(record) + "\n").encode())
    with pytest.raises(JournalCorrupt, match="line 1: record does not name the chain"):
        FileEffectJournal(path)


def forge_snapshot(path: Path) -> None:
    last = json.loads(path.read_bytes().splitlines()[-1])
    body = {
        "seq": last["seq"] + 1,
        "prev": last["hash"],
        "kind": "snapshot",
        "entries": [],
        "prev_auth": GENESIS_HASH,
    }
    record = {**body, "hash": digest_of_bytes(canonical_json(body).encode())}
    path.write_bytes((canonical_json(record) + "\n").encode())


def test_a_forged_snapshot_cannot_erase_effects_behind_a_plain_anchor(tmp_path: Path) -> None:
    path, anchor = tmp_path / "effects.journal", MemoryAnchor()
    with FileEffectJournal(path, anchor, require_anchor=True) as journal:
        settle_calls(journal, "=run1")
    forge_snapshot(path)
    with pytest.raises(TailUnauthenticated, match="only an anchor that authenticates records"):
        FileEffectJournal(path, anchor, require_anchor=True)


def test_a_journal_behind_a_plain_anchor_is_not_compacted(tmp_path: Path) -> None:
    path, anchor = tmp_path / "effects.journal", MemoryAnchor()
    with FileEffectJournal(path, anchor) as journal:
        settle_calls(journal)
    before = path.read_bytes()
    with FileEffectJournal(path, anchor) as reopened:
        assert reopened.compacted_on_open == 0
        assert reopened.state_of("c:run1:parse:1") is S.CONFIRMED
    assert path.read_bytes() == before
    assert list(tmp_path.glob("*.archive")) == []


def test_a_keyed_anchor_refuses_a_forged_snapshot(tmp_path: Path) -> None:
    with anchored(tmp_path) as journal:
        settle_calls(journal, "=run1")
    forge_snapshot(tmp_path / "j.log")
    with pytest.raises(TailUnauthenticated, match="record 1 ahead of the anchor"):
        anchored(tmp_path)


def test_an_anchor_failure_after_compaction_fails_the_open(tmp_path: Path) -> None:
    path, anchor = tmp_path / "effects.journal", FailingKeyedAnchor(tmp_path / "anchor")
    with FileEffectJournal(path, anchor) as journal:
        settle_calls(journal)
    lines = path.read_bytes().count(b"\n")
    anchor.fail = True
    with pytest.raises(OSError, match="anchor store down") as raised:
        FileEffectJournal(path, anchor)
    assert any("already replaced by its compacted snapshot" in n for n in raised.value.__notes__)
    assert json.loads(path.read_bytes())["kind"] == "snapshot"
    assert (tmp_path / f"effects.journal.{lines}.archive").exists()
    anchor.fail = False
    with FileEffectJournal(path, anchor) as recovered:
        assert recovered.anchor_status is AnchorStatus.CAUGHT_UP
        assert recovered.compacted_on_open == 0
        assert recovered.state_of("c:run1:parse:2") is S.DISPATCHED


def test_a_directory_sync_failure_after_compaction_fails_the_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal)

    def refuse(directory: Path) -> None:
        raise OSError("sync refused")

    monkeypatch.setattr(chainlog, "fsync_directory", refuse)
    with pytest.raises(OSError, match="sync refused"):
        FileEffectJournal(path)
    monkeypatch.undo()
    with FileEffectJournal(path) as reopened:
        assert reopened.state_of("c:run1:parse:2") is S.DISPATCHED


def test_a_failed_compaction_keeps_the_file(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "effects.journal"
    with FileEffectJournal(path) as journal:
        settle_calls(journal)
    before = path.read_bytes()
    lines = before.count(b"\n")
    (tmp_path / f"effects.journal.{lines}.archive").write_bytes(b"taken")
    with FileEffectJournal(path) as reopened:
        assert reopened.compacted_on_open == 0
        assert reopened.state_of("c:run1:parse:2") is S.DISPATCHED
        reopened.append("c:run1:parse:2", S.CONFIRMED)
    assert path.read_bytes().startswith(before)
    assert "compacting it failed" in caplog.text
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "effects.journal",
        f"effects.journal.{lines}.archive",
    ]
