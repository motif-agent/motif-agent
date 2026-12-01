import threading
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from motif.agent.core.audit import AuditEvent, AuditEventType, AuditUnavailable
from motif.agent.ext.audit import outbox as audit_outbox
from motif.agent.ext.audit.jsonl import JsonlAuditSink
from motif.agent.ext.audit.outbox import OutboxShipper, offset_path, quarantine_path


def event(number: int) -> AuditEvent:
    return AuditEvent(
        event_id=f"e{number}",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        event_type=AuditEventType.RUN_STARTED,
        run_id="run",
    )


def test_a_damaged_line_is_quarantined_not_dropped(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    log.append(event(1))
    with path.open("ab") as handle:
        handle.write(b'{"torn": \n')
    log.append(event(2))
    shipped: list[str] = []
    OutboxShipper(path, lambda records: shipped.extend(r["event_id"] for r in records)).ship_once()
    assert shipped == ["e1", "e2"]
    assert quarantine_path(path).read_bytes() == b'{"torn": \n'


def test_an_offset_off_a_line_boundary_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = JsonlAuditSink(path)
    log.append(event(1))
    log.append(event(2))
    offset_path(path).write_text("5", encoding="ascii")
    with pytest.raises(AuditUnavailable, match="line boundary"):
        OutboxShipper(path, lambda records: None).ship_once()


def test_the_offset_replace_is_made_durable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    synced: list[Path] = []
    monkeypatch.setattr(audit_outbox, "fsync_directory", synced.append, raising=False)
    OutboxShipper(path, lambda records: None).ship_once()
    assert synced == [tmp_path.resolve()]


def test_concurrent_shippers_do_not_ship_a_record_twice(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    JsonlAuditSink(path).append(event(1))
    inserting = threading.Event()
    release = threading.Event()
    shipped: list[str] = []

    def slow_insert(records: Sequence[Mapping[str, Any]]) -> None:
        inserting.set()
        assert release.wait(5)
        shipped.extend(r["event_id"] for r in records)

    def fast_insert(records: Sequence[Mapping[str, Any]]) -> None:
        shipped.extend(r["event_id"] for r in records)

    first = threading.Thread(target=OutboxShipper(path, slow_insert).ship_once)
    first.start()
    assert inserting.wait(5)
    second = threading.Thread(target=OutboxShipper(path, fast_insert).ship_once)
    second.start()
    second.join(0.2)
    release.set()
    first.join(5)
    second.join(5)
    assert shipped == ["e1"]
