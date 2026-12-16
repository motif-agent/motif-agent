"""The sync and async audit paths behave the same for every sink kind and failure policy.

A synchronous sink is driven through ``emit``/``authorization_guard``; an asynchronous
one through ``aemit``/``aauthorization_guard``. Policy changes are recorded eagerly on
the sync path and deferred to the next awaited write on the async path, so only what
an outside party can observe is compared: the sink's events, the observers' events and
whether operations are refused.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.sdk.audit.emitter import AUDIT_UNAVAILABLE, AuditEmitter, AuditWriteFailed
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL

T = AuditEventType
KINDS = ("sync", "async")

type Seen = tuple[str, str | None, str | None]


def fixed_clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC)


class SyncSink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self.down = False

    def append(self, event: AuditEvent) -> None:
        if self.down:
            raise OSError("disk full")
        self.events.append(event)


class AsyncSink(SyncSink):
    async def append(self, event: AuditEvent) -> None:  # type: ignore[override]
        super().append(event)


@dataclass
class Watcher:
    events: list[AuditEvent] = field(default_factory=list)

    def observe(self, event: AuditEvent) -> None:
        self.events.append(event)


def seen(events: list[AuditEvent]) -> list[Seen]:
    return [
        (
            str(event.event_type),
            event.policy_version,
            event.attributes.get("previous_policy_version"),
        )
        for event in events
    ]


def an_operation() -> Operation:
    return Operation(OperationKind.TOOL_CALL, DEFAULT_PRINCIPAL, "tool", "read", "d", run_id="r")


@dataclass
class Harness:
    kind: str
    fail_closed: bool
    sink: SyncSink = field(init=False)
    watcher: Watcher = field(default_factory=Watcher)
    emitter: AuditEmitter = field(init=False)

    def __post_init__(self) -> None:
        self.sink = SyncSink() if self.kind == "sync" else AsyncSink()
        self.emitter = AuditEmitter(
            sink=self.sink,
            clock=fixed_clock,
            fail_closed=self.fail_closed,
            policy_version="v1",
            observers=[self.watcher],
        )
        assert self.emitter.asynchronous is (self.kind == "async")

    async def emit(self, event_type: AuditEventType) -> None:
        if self.kind == "sync":
            self.emitter.emit(event_type, "r")
        else:
            await self.emitter.aemit(event_type, "r")

    async def authorize(self) -> str | None:
        if self.kind == "sync":
            return self.emitter.authorization_guard(an_operation())
        return await self.emitter.aauthorization_guard(an_operation())


V1 = (str(T.POLICY_CHANGED), "v1", None)
V2 = (str(T.POLICY_CHANGED), "v2", "v1")
V3 = (str(T.POLICY_CHANGED), "v3", "v2")
STARTED = (str(T.RUN_STARTED), "v3", None)
AUTHORIZED = (str(T.OPERATION_AUTHORIZED), "v3", None)
COMPLETED = (str(T.RUN_COMPLETED), "v3", None)


async def outage(harness: Harness) -> None:
    """v1 recorded, v2 and v3 announced while the sink is down, then it recovers."""
    harness.emitter.set_policy_version("v1")
    await harness.emit(T.RUN_STARTED)
    harness.sink.down = True
    harness.emitter.set_policy_version("v2")
    harness.emitter.set_policy_version("v3")
    if harness.fail_closed:
        with pytest.raises(AuditWriteFailed, match="policy change before run.completed"):
            await harness.emit(T.RUN_COMPLETED)
        assert await harness.authorize() == AUDIT_UNAVAILABLE
    else:
        await harness.emit(T.RUN_COMPLETED)
        assert await harness.authorize() is None
    harness.sink.down = False
    assert await harness.authorize() is None
    await harness.emit(T.RUN_COMPLETED)


@pytest.mark.parametrize("fail_closed", [True, False])
@pytest.mark.parametrize("kind", KINDS)
async def test_policy_changes_are_recorded_in_order_with_the_installed_version(
    kind: str, fail_closed: bool
) -> None:
    harness = Harness(kind, fail_closed)
    for version in ("v1", "v2", "v3"):
        harness.emitter.set_policy_version(version)
    harness.emitter.set_policy_version("v3")
    await harness.emit(T.RUN_STARTED)
    assert seen(harness.sink.events) == [V1, V2, V3, STARTED]
    assert seen(harness.watcher.events) == seen(harness.sink.events)
    assert harness.emitter.policy_version == "v3"
    assert harness.emitter.write_failures == 0


@pytest.mark.parametrize("kind", KINDS)
async def test_a_fail_closed_outage_keeps_policy_changes_and_refuses_until_recorded(
    kind: str,
) -> None:
    harness = Harness(kind, fail_closed=True)
    await outage(harness)
    started = (str(T.RUN_STARTED), "v1", None)
    assert seen(harness.sink.events) == [V1, started, V2, V3, AUTHORIZED, COMPLETED]
    assert seen(harness.watcher.events) == seen(harness.sink.events)
    assert harness.emitter.write_failures >= 1


@pytest.mark.parametrize("kind", KINDS)
async def test_a_fail_open_outage_counts_and_drops_the_same_events(kind: str) -> None:
    harness = Harness(kind, fail_closed=False)
    await outage(harness)
    started = (str(T.RUN_STARTED), "v1", None)
    assert seen(harness.sink.events) == [V1, started, AUTHORIZED, COMPLETED]
    dropped = [V2, V3, COMPLETED, AUTHORIZED]
    assert seen(harness.watcher.events) == [V1, started, *dropped, AUTHORIZED, COMPLETED]
    assert harness.emitter.write_failures == len(dropped)


@pytest.mark.parametrize("fail_closed", [True, False])
async def test_both_paths_leave_the_same_record_and_observations(fail_closed: bool) -> None:
    harnesses = [Harness(kind, fail_closed) for kind in KINDS]
    for harness in harnesses:
        await outage(harness)
    sync, asynchronous = harnesses
    assert seen(sync.sink.events) == seen(asynchronous.sink.events)
    assert seen(sync.watcher.events) == seen(asynchronous.watcher.events)
    if not fail_closed:
        assert sync.emitter.write_failures == asynchronous.emitter.write_failures
