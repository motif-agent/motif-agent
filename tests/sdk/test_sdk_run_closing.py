import asyncio
from typing import Any

import pytest

from motif.agent.core.audit import AuditEventType
from motif.agent.sdk import MODEL_ACTION, OperationKind, Runtime, SdkError
from motif.agent.sdk.testing import RecordedEvents

T = AuditEventType


def runtime_with(model: Any, recorded: RecordedEvents) -> Runtime:
    return Runtime.development(models={"slow": model}, observers=[recorded])


def ended(recorded: RecordedEvents) -> list[tuple[AuditEventType, str | None]]:
    return [
        (event.event_type, event.reason_code)
        for event in recorded.events
        if event.event_type in {T.RUN_COMPLETED, T.RUN_FAILED, T.OPERATION_FAILED}
    ]


async def test_a_run_cancelled_while_draining_records_its_end_after_its_operations() -> None:
    finished: list[str] = []

    async def slow(request: dict[str, Any]) -> dict[str, Any]:
        try:
            await asyncio.sleep(60)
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
                await asyncio.sleep(0.01)
    assert finished == ["cancelled"]
    assert ended(recorded) == [(T.OPERATION_FAILED, "cancelled"), (T.RUN_FAILED, "cancelled")]
    assert runtime.suspended_runs() == ()


async def test_a_run_whose_operations_ignore_cancellation_still_records_its_end() -> None:
    async def stubborn(request: dict[str, Any]) -> dict[str, Any]:
        for _ in range(3):
            try:
                await asyncio.sleep(0.2)
            except asyncio.CancelledError:
                continue
        return {}

    recorded = RecordedEvents()
    runtime = runtime_with(stubborn, recorded)
    with pytest.raises(SdkError, match="still has 1 operations"):
        async with runtime.run("r1", closing_seconds=0.01) as ctx:
            asyncio.get_running_loop().create_task(
                ctx.invoke(OperationKind.MODEL_CALL, "slow", MODEL_ACTION, {})
            )
            await asyncio.sleep(0.01)
    assert (T.RUN_FAILED, "SdkError") in ended(recorded)
    await asyncio.sleep(0.7)
