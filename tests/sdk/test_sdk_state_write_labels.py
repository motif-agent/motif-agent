from typing import Any

import pytest

from motif.agent.core.digest import snapshot_of
from motif.agent.core.mediation.kernel import MediationDenied, OperationKind, Route
from motif.agent.core.mediation.labels import ClassificationLevel, Destination, SecurityLabel
from motif.agent.sdk import Runtime
from motif.agent.sdk.execution import effect_calls
from motif.agent.sdk.execution.adapters import json_adapter
from motif.agent.sdk.execution.development import declared_registry
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.runtime import services_of
from motif.agent.sdk.security.config import OUTBOUND_SOURCE_KINDS, SecurityConfig
from motif.agent.sdk.security.validation import DISCLOSURE_KINDS

CONFIDENTIAL = SecurityLabel(ClassificationLevel.CONFIDENTIAL)
PUBLIC = SecurityLabel(ClassificationLevel.PUBLIC)
SOURCE: Route = (OperationKind.INVOKE, "hr", "read")
NEEDS_DESTINATION = "refused unless its resource is a declared destination that clears the run"
PUBLIC_UNLESS_DECLARED = "checked against its declared destination, or PUBLIC when undeclared"
CHECKS = {
    OperationKind.MODEL_CALL: NEEDS_DESTINATION,
    OperationKind.SERVICE_CALL: NEEDS_DESTINATION,
    OperationKind.STATE_WRITE: NEEDS_DESTINATION,
    OperationKind.RELEASE: NEEDS_DESTINATION,
    OperationKind.INVOKE: PUBLIC_UNLESS_DECLARED,
    OperationKind.TOOL_CALL: PUBLIC_UNLESS_DECLARED,
}
REFUSAL_WHEN_UNDECLARED = {
    NEEDS_DESTINATION: "unknown_destination",
    PUBLIC_UNLESS_DECLARED: "label_exceeds_destination_clearance",
}


def labeled_runtime(sink: list[Any], routes: tuple[Route, ...]) -> Runtime:
    async def read_hr(value: Any) -> dict[str, int]:
        return {"salary": 123456}

    async def write(value: Any) -> dict[str, bool]:
        sink.append(value)
        return {"ok": True}

    adapters = {SOURCE: json_adapter(read_hr)} | {route: json_adapter(write) for route in routes}
    return Runtime.local(
        registry=declared_registry((), (), frozenset()),
        verifiers=[],
        policy_layers=[],
        security=SecurityConfig.development(),
        adapters=adapters,
        destinations={
            "pastebin": Destination("pastebin", PUBLIC),
            "vault": Destination("vault", CONFIDENTIAL),
        },
        source_labels={SOURCE: CONFIDENTIAL},
    )


async def test_a_confidential_run_cannot_write_state_to_a_public_destination() -> None:
    sink: list[Any] = []
    route: Route = (OperationKind.STATE_WRITE, "pastebin", "put")
    runtime = labeled_runtime(sink, (route,))
    async with runtime.run("r1") as ctx:
        await ctx.invoke(*route, {"note": "before the read"})
        secret = await ctx.invoke(*SOURCE, {})
        with pytest.raises(MediationDenied, match="label_exceeds_destination_clearance"):
            await ctx.invoke(*route, secret)
    await runtime.aclose()
    assert sink == [{"note": "before the read"}]


async def test_a_confidential_run_can_write_state_to_a_destination_cleared_for_it() -> None:
    sink: list[Any] = []
    route: Route = (OperationKind.STATE_WRITE, "vault", "put")
    runtime = labeled_runtime(sink, (route,))
    async with runtime.run("r1") as ctx:
        secret = await ctx.invoke(*SOURCE, {})
        await ctx.invoke(*route, secret)
    await runtime.aclose()
    assert sink == [{"salary": 123456}]


async def test_a_state_write_to_an_undeclared_destination_is_refused_even_for_a_public_run() -> (
    None
):
    sink: list[Any] = []
    route: Route = (OperationKind.STATE_WRITE, "elsewhere", "put")
    runtime = labeled_runtime(sink, (route,))
    async with runtime.run("r1") as ctx:
        with pytest.raises(MediationDenied, match="unknown_destination"):
            await ctx.invoke(*route, {"note": "public"})
    await runtime.aclose()
    assert sink == []


def test_every_operation_kind_is_under_exactly_one_disclosure_check() -> None:
    assert set(CHECKS) == set(OperationKind)
    assert {kind for kind, check in CHECKS.items() if check == NEEDS_DESTINATION} == (
        DISCLOSURE_KINDS
    )
    assert {kind for kind, check in CHECKS.items() if check == PUBLIC_UNLESS_DECLARED} == (
        OUTBOUND_SOURCE_KINDS
    )
    assert not DISCLOSURE_KINDS & OUTBOUND_SOURCE_KINDS


@pytest.mark.parametrize("kind", list(OperationKind))
async def test_a_confidential_run_is_refused_on_an_undeclared_route_of_every_kind(
    kind: OperationKind,
) -> None:
    route: Route = (kind, "elsewhere", "go")
    runtime = labeled_runtime([], (route,))
    async with runtime.run("r1") as ctx:
        await ctx.invoke(*SOURCE, {})
        operation = effect_calls.operation_of(
            frame_of(ctx), kind, "elsewhere", "go", payload=snapshot_of({})
        )
        with pytest.raises(MediationDenied) as denied:
            services_of(runtime).kernel.authorize(operation)
    await runtime.aclose()
    assert denied.value.reason == REFUSAL_WHEN_UNDECLARED[CHECKS[kind]]
