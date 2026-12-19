import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent._internal.runtime.runs.run_identity import ExternalRunId, OpenRuns, RunSequence
from tystio.agent.kernel.digest import snapshot_of
from tystio.agent.kernel.operation import MediationDenied, Operation, OperationKind
from tystio.agent.kernel.reasons import RefusalReason
from tystio.agent.sdk.execution.development import VirtualClock
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL

ROUTE = (OperationKind.TOOL_CALL, "pay", "charge")
PAYLOAD = snapshot_of({"order": "o1"})
SEQUENCE = RunSequence()


def setup(calls: list[str]) -> tuple[Kernel, OpenRuns, Operation]:
    async def adapter(content: bytes, op: Operation) -> bytes:
        calls.append("called")
        return b"{}"

    runs = OpenRuns()
    kernel = Kernel(
        adapters={ROUTE: adapter},
        rules=[],
        clock=VirtualClock(),
        permit_ttl=timedelta(seconds=30),
        open_runs=runs,
    )
    issued = SEQUENCE.allocate(ExternalRunId(datetime(2026, 1, 1, tzinfo=UTC), "run-1"))
    runs.admit(issued, max_open=10, max_suspended=10)
    operation = Operation(
        kind=ROUTE[0],
        principal=DEFAULT_PRINCIPAL,
        resource=ROUTE[1],
        action=ROUTE[2],
        payload_digest=PAYLOAD.digest,
        run_id=issued.key,
        operation_id="op-1",
    )
    return kernel, runs, operation


async def test_a_run_retired_while_a_guard_waits_is_not_dispatched() -> None:
    calls: list[str] = []
    kernel, runs, operation = setup(calls)

    async def retiring_guard(op: Operation) -> None:
        await asyncio.sleep(0)
        runs.retire(op.run_id)

    kernel.add_execution_guard(retiring_guard)
    permit = kernel.authorize(operation)
    with pytest.raises(MediationDenied) as denied:
        await kernel.execute(permit.permit_id, PAYLOAD)
    assert denied.value.reason is RefusalReason.RUN_NOT_OPEN
    assert calls == []


async def test_a_guard_added_while_a_guard_waits_also_runs() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)

    def blocking_guard(op: Operation) -> RefusalReason:
        return RefusalReason.EXECUTION_GUARD_FAILED

    async def adding_guard(op: Operation) -> None:
        await asyncio.sleep(0)
        kernel.add_execution_guard(blocking_guard)

    kernel.add_execution_guard(adding_guard)
    permit = kernel.authorize(operation)
    with pytest.raises(MediationDenied) as denied:
        await kernel.execute(permit.permit_id, PAYLOAD)
    assert denied.value.reason is RefusalReason.EXECUTION_GUARD_FAILED
    assert calls == []


async def test_a_guard_added_late_that_allows_lets_the_call_through() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)
    late: list[str] = []

    def allowing_guard(op: Operation) -> None:
        late.append("checked")

    async def adding_guard(op: Operation) -> None:
        await asyncio.sleep(0)
        kernel.add_execution_guard(allowing_guard)

    kernel.add_execution_guard(adding_guard)
    permit = kernel.authorize(operation)
    assert await kernel.execute(permit.permit_id, PAYLOAD) == b"{}"
    assert late == ["checked"]
    assert calls == ["called"]


async def test_a_policy_change_while_a_guard_waits_refuses_the_dispatch() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)

    async def reloading_guard(op: Operation) -> None:
        await asyncio.sleep(0)
        kernel.set_policy_version("policy-2")

    kernel.add_execution_guard(reloading_guard)
    permit = kernel.authorize(operation)
    with pytest.raises(MediationDenied) as denied:
        await kernel.execute(permit.permit_id, PAYLOAD)
    assert denied.value.reason is RefusalReason.BINDING_CHANGED
    assert calls == []


async def test_an_adapter_swapped_while_a_guard_waits_is_not_called() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)

    async def replacement(content: bytes, op: Operation) -> bytes:
        calls.append("replacement")
        return b"{}"

    async def swapping_guard(op: Operation) -> None:
        await asyncio.sleep(0)
        kernel.replace_adapter(ROUTE, replacement, "adapter-2")

    kernel.add_execution_guard(swapping_guard)
    permit = kernel.authorize(operation)
    with pytest.raises(MediationDenied) as denied:
        await kernel.execute(permit.permit_id, PAYLOAD)
    assert denied.value.reason is RefusalReason.BINDING_CHANGED
    assert calls == []


async def test_one_permit_dispatches_once_under_concurrent_executors() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)
    permit = kernel.authorize(operation)

    async def attempt() -> str:
        try:
            await kernel.execute(permit.permit_id, PAYLOAD)
        except MediationDenied as denied:
            return str(denied.reason)
        return "dispatched"

    outcomes = await asyncio.gather(*(attempt() for _ in range(8)))
    assert outcomes.count("dispatched") == 1
    assert outcomes.count(str(RefusalReason.PERMIT_UNKNOWN_OR_CONSUMED)) == 7
    assert calls == ["called"]


def test_threads_racing_a_policy_change_never_dispatch_a_stale_permit() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)
    permits = [kernel.authorize(operation).permit_id for _ in range(64)]
    start = threading.Barrier(9)

    def dispatch(chunk: list[str]) -> list[str]:
        start.wait()
        outcomes = []
        for permit_id in chunk:
            try:
                asyncio.run(kernel.execute(permit_id, PAYLOAD))
            except MediationDenied as denied:
                outcomes.append(str(denied.reason))
            else:
                outcomes.append("dispatched")
        return outcomes

    def reload() -> None:
        start.wait()
        kernel.set_policy_version("policy-2")

    with ThreadPoolExecutor(max_workers=9) as pool:
        futures = [pool.submit(dispatch, permits[index::8]) for index in range(8)]
        pool.submit(reload).result()
        outcomes = [outcome for future in futures for outcome in future.result()]
    assert len(outcomes) == len(permits)
    assert set(outcomes) <= {"dispatched", str(RefusalReason.BINDING_CHANGED)}
    assert outcomes.count("dispatched") == len(calls)
    fresh = kernel.authorize(operation)
    asyncio.run(kernel.execute(fresh.permit_id, PAYLOAD))
    assert len(calls) == outcomes.count("dispatched") + 1


async def test_a_payload_guard_sees_the_exact_payload_and_refuses_before_dispatch() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)
    seen: list[bytes] = []

    def payload_guard(op: Operation, payload: bytes) -> str | None:
        seen.append(payload)
        return "too_much"

    kernel.add_payload_guard(payload_guard)
    permit = kernel.authorize(operation)
    with pytest.raises(MediationDenied, match="too_much"):
        await kernel.execute(permit.permit_id, PAYLOAD)
    assert seen == [PAYLOAD.content] and calls == []


async def test_a_payload_guard_that_raises_refuses_the_call() -> None:
    calls: list[str] = []
    kernel, _, operation = setup(calls)

    async def broken(op: Operation, payload: bytes) -> str | None:
        raise RuntimeError("down")

    kernel.add_payload_guard(broken)
    permit = kernel.authorize(operation)
    with pytest.raises(MediationDenied) as denied:
        await kernel.execute(permit.permit_id, PAYLOAD)
    assert denied.value.reason == RefusalReason.EXECUTION_GUARD_FAILED and calls == []
