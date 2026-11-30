import asyncio
import logging
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from motif.agent.core.audit import AuditEvent, AuditEventType
from motif.agent.sdk import (
    MODEL_ACTION,
    AgentRegistry,
    Context,
    ExecutionRequest,
    ExecutionStatus,
    NativeBackend,
    OperationKind,
    Runtime,
)
from motif.agent.sdk.audit import (
    _RUN_TRAIL,
    MAX_CONTEXT_RUNS,
    RUN_IDENTITY_ATTRIBUTE,
    AuditEmitter,
    FailureTally,
    OperationAudit,
)
from motif.agent.sdk.testing import RecordedEvents

T = AuditEventType
AUDIT_LOGGER = "motif.agent.sdk.audit"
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
    assert emitter.observer_failure_types == {"BrokenObserver": "RuntimeError"}
    messages = warnings_of(caplog)
    assert [m.split("(failure ")[1].split(";")[0] for m in messages] == ["1", "2", "4", "8"]
    assert messages[0].startswith("sdk/audit.py: observe: BrokenObserver: failed with RuntimeError")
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
    assert emitter.observer_failure_types == {
        "BrokenObserver": "RuntimeError",
        "OtherBrokenObserver": "KeyError",
    }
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
    assert emitter.trace_link_failure_types == {
        "link: BrokenTrace": "ValueError",
        "activate: BrokenTrace": "LookupError",
        "record_exchange: BrokenTrace": "TypeError",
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
    assert emitter.trace_link_failure_types == {"activate: BrokenTrace": "OSError"}


def test_the_tally_merges_sites_and_is_safe_to_read_while_counting() -> None:
    tally = FailureTally("sdk/audit.py", AUDIT_LOGGER)
    tally.record("observe", "A", ValueError())
    tally.record("link", "A", KeyError())
    assert tally.counts() == {"observe: A": 1, "link: A": 1}
    assert tally.counts("observe") == {"A": 1}
    assert tally.kinds("link") == {"A": "KeyError"}
    counted = tally.counts()
    counted["observe: A"] = 99
    assert tally.counts("observe") == {"A": 1}


async def slow_model_runtime(gate: asyncio.Event, events: RecordedEvents) -> Runtime:
    async def slow(request: dict[str, Any]) -> dict[str, Any]:
        if request["message"] == "late":
            await gate.wait()
        return {"text": "x"}

    return Runtime.development(models={"m": slow}, observers=[BrokenObserver(), events])


def registry(**agents: Any) -> AgentRegistry:
    held = AgentRegistry()
    for name, function in agents.items():
        held.register(name, function)
    return held


def identities(events: RecordedEvents, event_type: AuditEventType) -> list[str | None]:
    return [
        e.attributes.get(RUN_IDENTITY_ATTRIBUTE)
        for e in events.events
        if e.event_type is event_type
    ]


async def test_an_event_after_the_run_end_keeps_its_own_run_identity() -> None:
    gate, events = asyncio.Event(), RecordedEvents()
    runtime = await slow_model_runtime(gate, events)
    background: list[asyncio.Task[Any]] = []

    async def leaves_work_behind(ctx: Context) -> int:
        call = ctx.invoke(OperationKind.MODEL_CALL, "m", MODEL_ACTION, {"message": "late"})
        background.append(asyncio.create_task(call))
        await asyncio.sleep(0.01)
        return 1

    backend = NativeBackend(runtime, registry(a=leaves_work_behind))
    result = await backend.run(ExecutionRequest("run-1", "a"))
    assert result.status is ExecutionStatus.COMPLETED
    gate.set()
    await asyncio.gather(*background)
    order = [str(e.event_type) for e in events.events]
    assert order.index("run.completed") < order.index("operation.completed")
    started = identities(events, T.RUN_STARTED)
    assert started[0] is not None
    assert identities(events, T.OPERATION_COMPLETED) == started
    assert runtime.audit.observer_failures == {"BrokenObserver": len(events.events)}


async def test_a_late_event_is_never_attributed_to_a_later_execution_of_the_same_run_id() -> None:
    gate, events = asyncio.Event(), RecordedEvents()
    runtime = await slow_model_runtime(gate, events)
    background: list[asyncio.Task[Any]] = []

    async def leaves_work_behind(ctx: Context) -> int:
        call = ctx.invoke(OperationKind.MODEL_CALL, "m", MODEL_ACTION, {"message": "late"})
        background.append(asyncio.create_task(call))
        await asyncio.sleep(0.01)
        return 1

    released = asyncio.Event()

    async def second(ctx: Context) -> int:
        await ctx.invoke(OperationKind.MODEL_CALL, "m", MODEL_ACTION, {"message": "now"})
        gate.set()
        await asyncio.gather(*background)
        released.set()
        return 2

    backend = NativeBackend(runtime, registry(a=leaves_work_behind, b=second))
    await backend.run(ExecutionRequest("run-1", "a"))
    await asyncio.create_task(backend.run(ExecutionRequest("run-1", "b")))
    assert released.is_set()
    first, later = identities(events, T.RUN_STARTED)
    assert first != later
    completed = [
        (e.attributes.get(RUN_IDENTITY_ATTRIBUTE), e.operation_id)
        for e in events.events
        if e.event_type is T.OPERATION_COMPLETED
    ]
    authorized = {
        e.operation_id: e.attributes.get(RUN_IDENTITY_ATTRIBUTE)
        for e in events.events
        if e.event_type is T.OPERATION_AUTHORIZED
    }
    assert len(completed) == 2
    for identity, operation_id in completed:
        assert identity in (None, authorized[operation_id])
    assert (later, next(o for o, i in authorized.items() if i == later)) in completed


def test_an_operation_that_carries_its_run_identity_wins_over_the_tracked_one() -> None:
    sink = Kept()
    emitter = emitter_with(sink)
    emitter.emit(T.RUN_STARTED, "run-1", attributes={RUN_IDENTITY_ATTRIBUTE: "second"})
    with emitter.operation(unit(run_identity="first")):
        emitter.emit(T.OPERATION_COMPLETED, "run-1", operation_id="op-1")
        emitter.emit(T.OPERATION_COMPLETED, "run-2", operation_id="op-9")
    emitter.emit(T.OPERATION_COMPLETED, "run-1", operation_id="op-2")
    assert [e.attributes.get(RUN_IDENTITY_ATTRIBUTE) for e in sink.events[1:]] == [
        "first",
        None,
        "second",
    ]


def test_two_emitters_do_not_share_run_identities_and_the_context_trail_is_bounded() -> None:
    one, other = Kept(), Kept()
    first, second = emitter_with(one), emitter_with(other)
    for number in range(MAX_CONTEXT_RUNS * 3):
        first.emit(
            T.RUN_STARTED, f"run-{number}", attributes={RUN_IDENTITY_ATTRIBUTE: f"i{number}"}
        )
    first.emit(T.RUN_COMPLETED, "run-0", attributes={RUN_IDENTITY_ATTRIBUTE: "i0"})
    first.emit(T.BLOCK_STARTED, "run-0")
    first.emit(T.BLOCK_STARTED, "run-1")
    second.emit(T.BLOCK_STARTED, "run-1")
    assert RUN_IDENTITY_ATTRIBUTE not in one.events[-2].attributes
    assert one.events[-1].attributes[RUN_IDENTITY_ATTRIBUTE] == "i1"
    assert RUN_IDENTITY_ATTRIBUTE not in other.events[-1].attributes
    assert len(_RUN_TRAIL.get()) <= MAX_CONTEXT_RUNS
