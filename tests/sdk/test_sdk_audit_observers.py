import logging
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from motif.agent.core.assurance.release import ReleaseDecision
from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.sdk.audit.emitter import (
    AuditEmitter,
    FailureTally,
    OperationAudit,
)
from motif.agent.sdk.testing import RecordedEvents

T = AuditEventType
AUDIT_LOGGER = "motif.agent.sdk.audit.emitter"
SECRET = "user-secret-4242"


def fixed_clock() -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC)


class Kept:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)


class AsyncKept(Kept):
    async def append(self, event: AuditEvent) -> None:  # type: ignore[override]
        self.events.append(event)


class BrokenObserver:
    def observe(self, event: AuditEvent) -> None:
        raise RuntimeError(f"exporter down while handling {SECRET}")


class OtherBrokenObserver:
    def observe(self, event: AuditEvent) -> None:
        raise KeyError(SECRET)


def emitter_with(sink: Any, **options: Any) -> AuditEmitter:
    return AuditEmitter(
        sink=sink, clock=fixed_clock, fail_closed=True, policy_version="v1", **options
    )


def warnings_of(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == AUDIT_LOGGER]


def test_a_failing_observer_is_counted_and_warned_at_powers_of_two(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink, seen = Kept(), RecordedEvents()
    emitter = emitter_with(sink, observers=[BrokenObserver(), seen])
    with caplog.at_level(logging.WARNING, logger=AUDIT_LOGGER):
        for _ in range(9):
            emitter.emit(T.BLOCK_STARTED, "run-1", attributes={"note": SECRET})
    assert len(sink.events) == len(seen.events) == 9
    assert emitter.observer_failures == {"BrokenObserver": 9}
    messages = warnings_of(caplog)
    assert [m.split("(failure ")[1].split(";")[0] for m in messages] == ["1", "2", "4", "8"]
    assert messages[0].startswith(
        "sdk/audit/emitter.py: observe: BrokenObserver: failed with RuntimeError"
    )
    assert SECRET not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


async def test_the_awaited_path_counts_each_observer_separately(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = AsyncKept()
    emitter = emitter_with(sink, observers=[BrokenObserver(), OtherBrokenObserver()])
    emitter.set_policy_version("v2")
    with caplog.at_level(logging.WARNING, logger=AUDIT_LOGGER):
        await emitter.aemit(T.BLOCK_STARTED, "run-1")
        await emitter.aemit(T.BLOCK_COMPLETED, "run-1")
    assert [str(e.event_type) for e in sink.events] == [
        "policy.changed",
        "block.started",
        "block.completed",
    ]
    assert emitter.observer_failures == {"BrokenObserver": 3, "OtherBrokenObserver": 3}
    assert len(warnings_of(caplog)) == 4
    assert SECRET not in caplog.text


def test_a_healthy_emitter_reports_no_failures() -> None:
    emitter = emitter_with(Kept(), observers=[RecordedEvents()])
    emitter.emit(T.BLOCK_STARTED, "run-1")
    assert emitter.observer_failures == {}
    assert emitter.trace_link_failures == {}


class BrokenTrace:
    def __init__(self, *, exit_fails: bool = False) -> None:
        self._exit_fails = exit_fails

    def link(self, run_id: str, operation_id: str, parent: str | None) -> tuple[str, str] | None:
        raise ValueError(SECRET)

    def activate(self, run_id: str, operation_id: str) -> AbstractContextManager[object]:
        if not self._exit_fails:
            raise LookupError(SECRET)
        return self._scope()

    @contextmanager
    def _scope(self) -> Iterator[None]:
        try:
            yield
        finally:
            raise OSError(SECRET)

    def record_exchange(self, *args: object) -> None:
        raise TypeError(SECRET)


def unit(run_id: str = "run-1", **fields: Any) -> OperationAudit:
    return OperationAudit(run_id, "op-1", None, None, None, None, **fields)


async def test_trace_link_failures_are_counted_and_do_not_reach_the_adapter_caller(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = Kept()
    emitter = emitter_with(sink, trace_link=BrokenTrace())

    async def adapter(content: bytes, operation: Any) -> bytes:
        return content.upper()

    traced = emitter.traced(adapter)
    with caplog.at_level(logging.WARNING, logger=AUDIT_LOGGER):
        for _ in range(3):
            emitter.emit(T.BLOCK_STARTED, "run-1", operation_id="op-1")
            with emitter.operation(unit()):
                assert await traced(b"abc", cast(Any, None)) == b"ABC"
    assert len(sink.events) == 3
    assert sink.events[0].trace_id is None
    assert emitter.trace_link_failures == {
        "link: BrokenTrace": 3,
        "activate: BrokenTrace": 3,
        "record_exchange: BrokenTrace": 3,
    }
    assert len(warnings_of(caplog)) == 6
    assert SECRET not in caplog.text


async def test_a_trace_scope_that_fails_on_exit_keeps_the_result_and_the_original_error() -> None:
    emitter = emitter_with(Kept(), trace_link=BrokenTrace(exit_fails=True))
    with emitter.trace_scope("run-1", "op-1"):
        kept = "result"
    assert kept == "result"
    with pytest.raises(ZeroDivisionError):
        with emitter.trace_scope("run-1", "op-1"):
            raise ZeroDivisionError
    assert emitter.trace_link_failures == {"activate: BrokenTrace": 2}


def test_the_tally_merges_sites_and_is_safe_to_read_while_counting() -> None:
    tally = FailureTally("sdk/audit/emitter.py", AUDIT_LOGGER)
    tally.record("observe", "A", ValueError())
    tally.record("link", "A", KeyError())
    assert tally.counts() == {"observe: A": 1, "link: A": 1}
    assert tally.counts("observe") == {"A": 1}
    counted = tally.counts()
    counted["observe: A"] = 99
    assert tally.counts("observe") == {"A": 1}


class Forwarding:
    def __init__(self, inner: AsyncKept) -> None:
        self.inner = inner

    def append(self, event: AuditEvent) -> Any:
        return self.inner.append(event)


@pytest.mark.parametrize("fail_closed", [True, False])
def test_a_synchronous_append_that_returns_an_awaitable_is_not_counted_as_written(
    fail_closed: bool,
) -> None:
    from motif.agent.sdk.audit.emitter import AuditWriteFailed

    inner = AsyncKept()
    emitter = AuditEmitter(
        sink=Forwarding(inner), clock=fixed_clock, fail_closed=fail_closed, policy_version="v"
    )
    assert emitter.asynchronous is False
    if fail_closed:
        with pytest.raises(AuditWriteFailed):
            emitter.emit(T.RUN_STARTED, "r")
    else:
        emitter.emit(T.RUN_STARTED, "r")
    assert emitter.write_failures == 1
    assert inner.events == []


class RefusesPolicyChanges(Kept):
    def append(self, event: AuditEvent) -> None:
        if event.event_type is T.POLICY_CHANGED:
            raise OSError("disk full")
        super().append(event)


@pytest.mark.parametrize("threaded", [False, True])
async def test_an_unrecorded_policy_change_stops_the_next_fail_closed_event(
    threaded: bool,
) -> None:
    from motif.agent.ext.audit.asynchronous import ThreadedAuditSink
    from motif.agent.sdk.audit.emitter import AuditWriteFailed

    inner = RefusesPolicyChanges()
    sink: Any = ThreadedAuditSink(inner) if threaded else inner
    emitter = AuditEmitter(sink=sink, clock=fixed_clock, fail_closed=True, policy_version="v1")
    try:
        emitter.set_policy_version("v2")
        with pytest.raises(AuditWriteFailed, match="policy change"):
            await emitter.aemit(T.RELEASE_DECIDED, "r", decision=ReleaseDecision.RELEASE)
        assert inner.events == []
    finally:
        if threaded:
            sink.close()


def test_policy_changes_are_recorded_from_one_event_loop_after_another() -> None:
    import asyncio
    import time

    from motif.agent.core.mediation.kernel import Operation, OperationKind
    from motif.agent.ext.audit.asynchronous import ThreadedAuditSink
    from motif.agent.sdk.execution.runtime import DEFAULT_PRINCIPAL

    class Slow(Kept):
        def append(self, event: AuditEvent) -> None:
            time.sleep(0.02)
            super().append(event)

    inner = Slow()
    sink = ThreadedAuditSink(inner)
    emitter = AuditEmitter(sink=sink, clock=fixed_clock, fail_closed=True, policy_version="v0")
    operation = Operation(OperationKind.TOOL_CALL, DEFAULT_PRINCIPAL, "b", "read", "d", run_id="r")

    async def burst(version: str) -> list[Any]:
        emitter.set_policy_version(version)
        guards = (emitter.aauthorization_guard(operation) for _ in range(3))
        return await asyncio.gather(*guards, return_exceptions=True)

    try:
        assert asyncio.run(burst("v1")) == [None, None, None]
        assert asyncio.run(burst("v2")) == [None, None, None]
    finally:
        sink.close()
    changes = [e.policy_version for e in inner.events if e.event_type is T.POLICY_CHANGED]
    assert changes == ["v1", "v2"]


class RefusesEverything(Kept):
    def append(self, event: AuditEvent) -> None:
        raise OSError("disk full")


def test_a_run_end_that_was_not_recorded_still_reaches_observers_marked_as_such() -> None:
    from motif.agent.sdk.audit.emitter import UNRECORDED_ATTRIBUTE, AuditWriteFailed

    seen = RecordedEvents()
    emitter = AuditEmitter(
        sink=RefusesEverything(),
        clock=fixed_clock,
        fail_closed=True,
        policy_version="v",
        observers=[seen],
    )
    for event_type in (T.OPERATION_AUTHORIZED, T.RUN_FAILED):
        with pytest.raises(AuditWriteFailed):
            emitter.emit(event_type, "r")
    assert seen.types() == [T.RUN_FAILED]
    assert seen.events[0].attributes[UNRECORDED_ATTRIBUTE] == "true"


def test_a_deferred_policy_change_is_recorded_once_when_two_event_loops_drain_it() -> None:
    import asyncio
    import threading

    arrived = threading.Event()
    release = threading.Event()

    class HoldsPolicyChanges(AsyncKept):
        async def append(self, event: AuditEvent) -> None:  # type: ignore[override]
            if event.event_type is T.POLICY_CHANGED:
                arrived.set()
                await asyncio.to_thread(release.wait, 5)
            self.events.append(event)

    sink = HoldsPolicyChanges()
    emitter = emitter_with(sink)
    emitter.set_policy_version("v2")
    failures: list[BaseException] = []

    def emit() -> None:
        try:
            asyncio.run(emitter.aemit(T.RELEASE_DECIDED, "r", decision=ReleaseDecision.RELEASE))
        except BaseException as error:
            failures.append(error)

    first = threading.Thread(target=emit)
    first.start()
    assert arrived.wait(5)
    second = threading.Thread(target=emit)
    second.start()
    second.join(1)
    release.set()
    first.join(5)
    second.join(5)
    assert failures == []
    assert sorted(event.event_type for event in sink.events) == sorted(
        [T.POLICY_CHANGED, T.RELEASE_DECIDED, T.RELEASE_DECIDED]
    )


async def test_a_policy_change_that_failed_is_recorded_again_ahead_of_later_ones() -> None:
    from motif.agent.sdk.audit.emitter import AuditWriteFailed

    class RefusesOnce(AsyncKept):
        refused = False

        async def append(self, event: AuditEvent) -> None:  # type: ignore[override]
            if event.event_type is T.POLICY_CHANGED and not self.refused:
                self.refused = True
                raise OSError("disk full")
            self.events.append(event)

    sink = RefusesOnce()
    emitter = emitter_with(sink)
    emitter.set_policy_version("v2")
    emitter.set_policy_version("v3")
    with pytest.raises(AuditWriteFailed, match="policy change"):
        await emitter.aemit(T.RELEASE_DECIDED, "r", decision=ReleaseDecision.RELEASE)
    await emitter.aemit(T.RELEASE_DECIDED, "r", decision=ReleaseDecision.RELEASE)
    previous = [
        event.attributes.get("previous_policy_version")
        for event in sink.events
        if event.event_type is T.POLICY_CHANGED
    ]
    assert previous == [None, "v2"]
