import asyncio
from typing import Any

import pytest

from tystio.agent.kernel.audit import AuditEvent, AuditEventType
from tystio.agent.sdk import MODEL_ACTION, OperationKind, RunIdActive, Runtime, SdkError
from tystio.agent.sdk.audit.emitter import RUN_END_EVENTS
from tystio.agent.sdk.execution.backend import AgentRegistry, ExecutionRequest, NativeBackend
from tystio.agent.sdk.execution.lifecycle import current_run
from tystio.agent.sdk.execution.runtime import services_of
from tystio.agent.sdk.testing import RecordedEvents
from waiting import park, until

T = AuditEventType


def runtime_with(model: Any, recorded: RecordedEvents) -> Runtime:
    return Runtime.development(models={"slow": model}, observers=[recorded])


def ended(recorded: RecordedEvents) -> list[tuple[AuditEventType, str | None]]:
    return [
        (event.event_type, event.reason_code)
        for event in recorded.events
        if event.event_type in {T.RUN_COMPLETED, T.RUN_FAILED, T.OPERATION_FAILED}
    ]


class Stubborn:
    """A model call that ignores cancellation until the test releases it."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.released = asyncio.Event()
        self.returned = False

    async def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        self.started.set()
        while not self.released.is_set():
            try:
                await self.released.wait()
            except asyncio.CancelledError:
                continue
        self.returned = True
        return {}

    async def release(self) -> None:
        self.released.set()
        await until(lambda: self.returned)


async def test_a_run_cancelled_while_draining_records_its_end_after_its_operations() -> None:
    finished: list[str] = []
    started = asyncio.Event()

    async def slow(request: dict[str, Any]) -> dict[str, Any]:
        started.set()
        try:
            await park()
        except asyncio.CancelledError:
            finished.append("cancelled")
            raise
        return {}

    recorded = RecordedEvents()
    runtime = runtime_with(slow, recorded)
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.2):
            async with runtime.run("r1") as ctx:
                asyncio.get_running_loop().create_task(
                    ctx.invoke(OperationKind.MODEL_CALL, "slow", MODEL_ACTION, {})
                )
                await started.wait()
    assert finished == ["cancelled"]
    assert ended(recorded) == [(T.OPERATION_FAILED, "cancelled"), (T.RUN_FAILED, "cancelled")]
    assert runtime.suspended_runs() == ()


async def test_a_run_whose_operations_ignore_cancellation_still_records_its_end() -> None:
    stubborn = Stubborn()
    recorded = RecordedEvents()
    runtime = runtime_with(stubborn, recorded)
    with pytest.raises(SdkError, match="still has 1 operations"):
        async with runtime.run("r1", closing_seconds=0.01) as ctx:
            asyncio.get_running_loop().create_task(
                ctx.invoke(OperationKind.MODEL_CALL, "slow", MODEL_ACTION, {})
            )
            await stubborn.started.wait()
    assert (T.RUN_FAILED, "SdkError") in ended(recorded)
    await stubborn.release()


async def test_a_backend_run_whose_operations_ignore_cancellation_records_its_end() -> None:
    stubborn = Stubborn()

    async def leaves_a_call_behind(ctx: Any) -> dict[str, str]:
        asyncio.get_running_loop().create_task(
            ctx.invoke(OperationKind.MODEL_CALL, "slow", MODEL_ACTION, {})
        )
        await stubborn.started.wait()
        return {}

    recorded = RecordedEvents()
    agents = AgentRegistry()
    agents.register("stubborn", leaves_a_call_behind)
    backend = NativeBackend(runtime_with(stubborn, recorded), agents, closing_seconds=0.01)
    with pytest.raises(SdkError, match="still has 1 operations"):
        await backend.run(ExecutionRequest("r1", "stubborn", {}))
    assert (T.RUN_FAILED, "SdkError") in ended(recorded)
    await stubborn.release()


class FailsTheRunEnd:
    def __init__(self) -> None:
        self.ending = asyncio.Event()
        self.gate = asyncio.Event()

    async def append(self, event: AuditEvent) -> None:
        if event.event_type in RUN_END_EVENTS:
            self.ending.set()
            await self.gate.wait()
            raise OSError("disk full")


async def test_a_run_cancelled_while_its_end_is_written_is_suspended_when_the_write_fails() -> None:
    sink = FailsTheRunEnd()
    runtime = Runtime.development(audit=sink)
    services_of(runtime).audit._fail_closed = True

    async def body() -> None:
        async with runtime.run("r1"):
            pass

    task = asyncio.create_task(body())
    await sink.ending.wait()
    task.cancel()
    sink.gate.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert runtime.suspended_runs() == ("r1",)
    with pytest.raises(RunIdActive, match="run_id_suspended"):
        async with runtime.run("r1"):
            pass


async def test_a_backend_run_opens_and_closes_like_a_runtime_run() -> None:
    runtime = Runtime.development()
    closed: list[str] = []
    inside: list[bool] = []

    async def closer(run_id: str) -> None:
        closed.append(run_id)

    async def agent(ctx: Any) -> dict[str, int]:
        inside.append(current_run() is not None)
        return {"ok": 1}

    services_of(runtime)._runs.add_closer(closer)
    agents = AgentRegistry()
    agents.register("a", agent)
    async with runtime.run("plain"):
        inside.append(current_run() is not None)
    await NativeBackend(runtime, agents).run(ExecutionRequest("via-backend", "a", {}))
    assert closed == ["plain", "via-backend"]
    assert inside == [True, True]
