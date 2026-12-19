import hashlib
import json
import logging
import os
import stat
import threading
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.ext.audit.outbox import (
    OutboxAuditSink,
    OutboxShipper,
    offset_path,
    quarantine_path,
    shipped_offset,
)
from tystio.agent.kernel.audit import AuditEvent, AuditEventType, AuditUnavailable


def event(number: int) -> AuditEvent:
    return AuditEvent(
        event_id=f"e{number}",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=AuditEventType.RUN_STARTED,
        run_id="run",
    )


class Collector:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def __call__(self, records: Sequence[Mapping[str, Any]]) -> None:
        self.batches.append([str(r["event_id"]) for r in records])


def test_validation_of_limits(tmp_path: Path) -> None:
    log = JsonlAuditSink(tmp_path / "a.jsonl")
    for refused in (0, True, 1.0):
        with pytest.raises(ValueError, match="max_pending_bytes: must be at least 1"):
            OutboxAuditSink(log, max_pending_bytes=refused)  # type: ignore[arg-type]
        for name in ("batch_size", "rotate_bytes", "max_read_bytes"):
            with pytest.raises(ValueError, match=f"{name}: must be at least 1"):
                OutboxShipper(tmp_path / "a.jsonl", Collector(), **{name: refused})  # type: ignore[arg-type]


def test_shipping_in_batches_advances_the_offset(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    for number in range(5):
        log.append(event(number))
    collected = Collector()
    shipper = OutboxShipper(path, collected, batch_size=2)
    assert shipper.ship_once() == 2
    lines = path.read_bytes().splitlines(keepends=True)
    assert shipped_offset(path) == len(lines[0]) + len(lines[1])
    assert offset_path(path).read_text(encoding="ascii") == (
        f"{shipped_offset(path)} {len(lines[1])} {hashlib.sha256(lines[1]).hexdigest()}"
    )
    assert shipper.ship_once() == 2
    assert shipper.ship_once() == 1
    assert shipper.ship_once() == 0
    assert collected.batches == [["e0", "e1"], ["e2", "e3"], ["e4"]]
    assert shipped_offset(path) == path.stat().st_size


def test_blank_lines_and_partial_tails_wait(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    with path.open("ab") as handle:
        handle.write(b"\n   \n" + b'{"event_id": "e2"')
    collected = Collector()
    shipper = OutboxShipper(path, collected)
    assert shipper.ship_once() == 1
    with path.open("ab") as handle:
        handle.write(b"}\n")
    assert shipper.ship_once() == 1
    assert collected.batches == [["e1"], ["e2"]]
    assert not quarantine_path(path).exists()


def test_records_without_event_ids_are_quarantined(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "audit.jsonl"
    path.write_bytes(b'{"event_id": 1}\n[1]\n' + b"[" * 50_000 + b"\n")
    quarantine_path(path).write_bytes(b"old\n")
    quarantine_path(path).chmod(0o600)
    collected = Collector()
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.audit.outbox"):
        assert OutboxShipper(path, collected).ship_once() == 0
    assert collected.batches == []
    assert quarantine_path(path).read_bytes().splitlines()[:3] == [
        b"old",
        b'{"event_id": 1}',
        b"[1]",
    ]
    assert caplog.text.count("quarantined a damaged line") == 3
    assert shipped_offset(path) == path.stat().st_size


def test_an_open_quarantine_file_is_closed_to_others_and_shipping_goes_on(
    tmp_path: Path,
) -> None:
    path = tmp_path / "audit.jsonl"
    path.write_bytes(b"[1]\n")
    quarantine_path(path).write_bytes(b"")
    quarantine_path(path).chmod(0o644)
    assert OutboxShipper(path, Collector()).ship_once() == 0
    assert quarantine_path(path).read_bytes() == b"[1]\n"
    assert shipped_offset(path) == path.stat().st_size
    assert stat.S_IMODE(quarantine_path(path).stat().st_mode) == 0o600


def test_a_missing_log_ships_nothing(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    assert OutboxShipper(path, Collector()).ship_once() == 0
    assert not offset_path(path).exists()


def test_an_overlong_line_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    path.write_bytes(b"x" * 64)
    with pytest.raises(AuditUnavailable, match="a line is longer than 16 bytes"):
        OutboxShipper(path, Collector(), max_read_bytes=16).ship_once()


def test_offset_recovery_rules(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "audit.jsonl"
    assert shipped_offset(path) == 0
    JsonlAuditSink(path).append(event(1))
    offset_path(path).write_text("", encoding="ascii")
    assert shipped_offset(path) == 0
    offset_path(path).write_text("abc", encoding="ascii")
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.audit.outbox"):
        assert shipped_offset(path) == 0
    assert "unreadable offset, shipping from the start" in caplog.text
    offset_path(path).write_text("999999", encoding="ascii")
    assert shipped_offset(path) == 0
    offset_path(path).write_text("-1", encoding="ascii")
    assert shipped_offset(path) == 0


def test_a_fully_shipped_large_log_rotates(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    log.append(event(1))
    log.append(event(2))
    collected = Collector()
    assert OutboxShipper(path, collected, rotate_bytes=10, batch_size=1).ship_once() == 1
    assert path.stat().st_size > 0
    assert OutboxShipper(path, collected, rotate_bytes=10).ship_once() == 1
    assert path.read_bytes() == b""
    assert shipped_offset(path) == 0
    log.append(event(3))
    assert OutboxShipper(path, collected).ship_once() == 1
    assert collected.batches == [["e1"], ["e2"], ["e3"]]


def test_outbox_sink_applies_back_pressure(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = OutboxAuditSink(JsonlAuditSink(path), max_pending_bytes=1)
    assert (sink.path, sink.max_pending_bytes) == (path, 1)
    assert sink.pending_bytes() == 0
    sink.append(event(1))
    assert sink.pending_bytes() == path.stat().st_size
    with pytest.raises(AuditUnavailable, match=r"unshipped bytes reach the limit 1"):
        sink.append(event(2))
    OutboxShipper(path, Collector()).ship_once()
    assert sink.pending_bytes() == 0
    sink.append(event(2))
    records = [json.loads(line)["event_id"] for line in path.read_bytes().splitlines()]
    assert records == ["e1", "e2"]


def test_a_failed_insert_does_not_advance_the_offset(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))

    def failing(records: Sequence[Mapping[str, Any]]) -> None:
        raise ConnectionError("warehouse down")

    with pytest.raises(ConnectionError):
        OutboxShipper(path, failing).ship_once()
    assert shipped_offset(path) == 0
    collected = Collector()
    assert OutboxShipper(path, collected).ship_once() == 1
    assert collected.batches == [["e1"]]


def test_an_append_during_rotation_waits_and_is_not_refused_for_shipped_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "audit.jsonl"
    sink = OutboxAuditSink(JsonlAuditSink(path), max_pending_bytes=1)
    sink.append(event(1))
    outcomes: list[BaseException | None] = []
    waited: list[bool] = []
    truncate = os.ftruncate

    def append() -> None:
        try:
            sink.append(event(2))
        except AuditUnavailable as refused:
            outcomes.append(refused)
        else:
            outcomes.append(None)

    appender = threading.Thread(target=append)

    def truncate_while_an_append_arrives(descriptor: int, length: int) -> None:
        appender.start()
        appender.join(0.2)
        waited.append(appender.is_alive())
        truncate(descriptor, length)

    monkeypatch.setattr(os, "ftruncate", truncate_while_an_append_arrives)
    collected = Collector()
    assert OutboxShipper(path, collected, rotate_bytes=10).ship_once() == 1
    appender.join(5)
    assert waited == [True]
    assert outcomes == [None]
    assert sink.pending_bytes() == path.stat().st_size > 0
    assert OutboxShipper(path, collected).ship_once() == 1
    assert collected.batches == [["e1"], ["e2"]]


def test_a_crash_while_rotating_never_ships_the_log_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    log.append(event(1))
    log.append(event(2))
    collected = Collector()
    assert OutboxShipper(path, collected, batch_size=1).ship_once() == 1
    recorded = OutboxShipper._record_offset

    def crash_on_reset(shipper: OutboxShipper, offset: int, tail: bytes = b"") -> None:
        if offset == 0:
            raise OSError("crashed while rotating")
        recorded(shipper, offset, tail)

    monkeypatch.setattr(OutboxShipper, "_record_offset", crash_on_reset)
    with pytest.raises(OSError, match="crashed while rotating"):
        OutboxShipper(path, collected, rotate_bytes=10).ship_once()
    monkeypatch.undo()
    assert path.read_bytes() == b""
    assert OutboxShipper(path, collected).ship_once() == 0
    log.append(event(3))
    assert OutboxShipper(path, collected).ship_once() == 1
    assert collected.batches == [["e1"], ["e2"], ["e3"]]


def test_a_crash_while_rotating_loses_no_record_appended_past_the_old_offset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    for number in range(3):
        log.append(event(number))
    collected = Collector()
    assert OutboxShipper(path, collected).ship_once() == 3
    old_offset = shipped_offset(path)
    recorded = OutboxShipper._record_offset

    def crash_on_reset(shipper: OutboxShipper, offset: int, tail: bytes = b"") -> None:
        if offset == 0:
            raise OSError("crashed while rotating")
        recorded(shipper, offset, tail)

    monkeypatch.setattr(OutboxShipper, "_record_offset", crash_on_reset)
    with pytest.raises(OSError, match="crashed while rotating"):
        OutboxShipper(path, collected, rotate_bytes=10).ship_once()
    monkeypatch.undo()
    for number in range(3, 9):
        log.append(event(number))
    assert path.stat().st_size > old_offset
    with caplog.at_level(logging.WARNING, logger="tystio.agent.ext.audit.outbox"):
        assert shipped_offset(path) == 0
        assert OutboxShipper(path, collected).ship_once() == 6
    assert "the log was rotated after this offset" in caplog.text
    assert collected.batches == [["e0", "e1", "e2"], [f"e{n}" for n in range(3, 9)]]


@pytest.mark.parametrize("text", ["5 1", "5 1 x y", "5 0 abc", "5 9 abc"])
def test_an_offset_with_a_bad_tail_ships_from_the_start(tmp_path: Path, text: str) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    offset_path(path).write_text(text, encoding="ascii")
    assert shipped_offset(path) == 0


def test_an_offset_without_a_tail_is_still_read(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    JsonlAuditSink(path).append(event(2))
    first = len(path.read_bytes().splitlines(keepends=True)[0])
    offset_path(path).write_text(str(first), encoding="ascii")
    collected = Collector()
    assert OutboxShipper(path, collected).ship_once() == 1
    assert collected.batches == [["e2"]]
