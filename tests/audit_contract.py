import inspect
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from tystio.agent.kernel.audit import AuditEvent, AuditEventType, AuditUnavailable

START = datetime(2026, 1, 1, tzinfo=UTC)


def event(number: int, run_id: str = "run-1", **fields: object) -> AuditEvent:
    return AuditEvent(
        event_id=f"event-{number}",
        timestamp=START + timedelta(seconds=number),
        event_type=AuditEventType.OPERATION_COMPLETED,
        run_id=run_id,
        **fields,  # type: ignore[arg-type]
    )


@dataclass
class AuditHarness:
    sink: object
    read: Callable[[], Sequence[AuditEvent]]
    broken: Callable[[], object]
    close: Callable[[], Awaitable[None] | None] = lambda: None


async def appended(sink: object, item: AuditEvent) -> None:
    outcome = sink.append(item)  # type: ignore[attr-defined]
    if inspect.isawaitable(outcome):
        await outcome


async def finished(harness: AuditHarness) -> None:
    outcome = harness.close()
    if inspect.isawaitable(outcome):
        await outcome


class AuditSinkContract:
    async def test_events_read_back_equal_and_in_order(self, harness: AuditHarness) -> None:
        written = [
            event(1),
            event(2, agent_id="a", attributes={"k": "v"}),
            event(3, run_id="run-2", decision="allow", reason_code="ok", replayed=True),
        ]
        for item in written:
            await appended(harness.sink, item)
        await finished(harness)
        assert list(harness.read()) == written

    async def test_a_batch_reads_back_like_single_appends(self, harness: AuditHarness) -> None:
        batch = [event(number) for number in range(1, 6)]
        write_many = getattr(harness.sink, "append_many", None)
        if write_many is None:
            for item in batch:
                await appended(harness.sink, item)
        else:
            write_many(batch)
        await finished(harness)
        assert list(harness.read()) == batch

    async def test_a_write_that_cannot_land_raises_audit_unavailable(
        self, harness: AuditHarness
    ) -> None:
        await finished(harness)
        with pytest.raises(AuditUnavailable):
            await appended(harness.broken(), event(1))


__all__ = ["AuditHarness", "AuditSinkContract", "event"]
