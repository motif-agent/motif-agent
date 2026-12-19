from datetime import UTC, datetime

import pytest

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk.audit.emitter import AuditEmitter, AuditWriteFailed

T = AuditEventType


def fixed_clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC)


class Outage:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self.down = False

    def append(self, event: AuditEvent) -> None:
        if self.down:
            raise OSError("disk full")
        self.events.append(event)


class AsyncOutage(Outage):
    async def append(self, event: AuditEvent) -> None:  # type: ignore[override]
        super().append(event)


def changes_in(sink: Outage) -> list[tuple[str | None, str | None]]:
    return [
        (event.policy_version, event.attributes.get("previous_policy_version"))
        for event in sink.events
        if event.event_type is T.POLICY_CHANGED
    ]


def emitter_on(sink: Outage) -> AuditEmitter:
    return AuditEmitter(sink=sink, clock=fixed_clock, fail_closed=True, policy_version="v1")


async def test_deferred_policy_changes_each_carry_the_version_they_announced() -> None:
    sink = AsyncOutage()
    emitter = emitter_on(sink)
    for version in ("v1", "v2", "v3"):
        emitter.set_policy_version(version)
    await emitter.aemit(T.RUN_STARTED, "r")
    assert changes_in(sink) == [("v1", None), ("v2", "v1"), ("v3", "v2")]


async def test_every_policy_change_during_a_sink_outage_is_recorded_in_order_afterwards() -> None:
    sink = Outage()
    emitter = emitter_on(sink)
    emitter.set_policy_version("v1")
    sink.down = True
    emitter.set_policy_version("v2")
    emitter.set_policy_version("v3")
    with pytest.raises(AuditWriteFailed, match="policy change before run.started"):
        await emitter.aemit(T.RUN_STARTED, "r")
    sink.down = False
    await emitter.aemit(T.RUN_STARTED, "r")
    assert changes_in(sink) == [("v1", None), ("v2", "v1"), ("v3", "v2")]
    assert [event.event_type for event in sink.events][-1] is T.RUN_STARTED


async def test_a_policy_change_recorded_late_keeps_the_time_it_was_announced() -> None:
    moments = iter(datetime(2026, 1, day, tzinfo=UTC) for day in range(1, 10))
    sink = Outage()
    emitter = AuditEmitter(
        sink=sink, clock=lambda: next(moments), fail_closed=True, policy_version="v1"
    )
    sink.down = True
    emitter.set_policy_version("v2")
    sink.down = False
    await emitter.aemit(T.RUN_STARTED, "r")
    assert [event.timestamp.day for event in sink.events] == [1, 2]
