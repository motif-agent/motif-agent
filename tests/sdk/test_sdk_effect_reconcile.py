from dataclasses import replace
from typing import Any

import pytest

from app_support import Recorded
from tystio.agent.adapters.journal.memory import InMemoryJournal
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.effects.state import LookupResult, RecoveryMode
from tystio.agent.kernel.operation import Operation
from tystio.agent.sdk import (
    EffectIdConflict,
    EffectState,
    OperationKind,
    PolicyLayer,
    Runtime,
    RuntimeClosed,
    SdkError,
    SecurityConfig,
)
from tystio.agent.sdk.execution.development import DEVELOPMENT_LAYER, declared_registry

ROUTE = (OperationKind.TOOL_CALL, "payment", "charge")
CHARGE = {"payment_id": "P-7", "amount": 1200}


class UnsettledJournal(InMemoryJournal):
    def dispatch_settled(self, effect_id: str) -> bool:
        return False


async def lost_response(content: bytes, operation: Operation) -> bytes:
    raise TimeoutError("the response was lost")


def answering(result: LookupResult, asked: list[str] | None = None) -> Any:
    async def lookup(effect_id: str) -> LookupResult:
        if asked is not None:
            asked.append(effect_id)
        return result

    return lookup


def runtime_for(
    recovery: RecoveryMode = RecoveryMode.STATUS_LOOKUP,
    *,
    audit: Any = None,
    journal: Any = None,
) -> Runtime:
    return Runtime.local(
        registry=declared_registry([], []),
        verifiers=[],
        policy_layers=[PolicyLayer(DEVELOPMENT_LAYER)],
        security=replace(SecurityConfig.development(), allow_volatile_effect_journal=True),
        adapters={ROUTE: lost_response},
        recovery={ROUTE: recovery},
        audit=audit,
        journal=journal,
    )


async def unknown_charge(runtime: Runtime) -> None:
    async with runtime.run("pay") as ctx:
        outcome = await ctx.call("payment", "charge", CHARGE, effect_id="P-7")
    assert outcome.state is EffectState.UNKNOWN


async def test_an_applied_lookup_confirms_the_charge_and_is_audited_as_the_operator() -> None:
    sink = Recorded()
    runtime = runtime_for(audit=sink)
    await unknown_charge(runtime)
    asked: list[str] = []
    lookup = answering(LookupResult.APPLIED, asked)
    state = await runtime.reconcile_effect("P-7", lookup, operator="oncall-1")
    await runtime.aclose()
    assert (state, asked) == (EffectState.CONFIRMED, ["P-7"])
    decided = [e for e in sink.events if e.principal_id == "oncall-1"]
    assert [(e.event_type, e.reason_code, e.decision) for e in decided] == [
        (AuditEventType.OPERATION_AUTHORIZED, "status_lookup_reconciliation", None),
        (AuditEventType.EFFECT_TRANSITIONED, None, "confirmed"),
    ]
    assert decided[0].target == "effect:reconcile"


@pytest.mark.parametrize(
    ("found", "state"),
    [
        (LookupResult.NOT_APPLIED, EffectState.FAILED),
        (LookupResult.UNCERTAIN, EffectState.HUMAN_REVIEW),
    ],
)
async def test_the_lookup_answer_decides_the_recorded_state(
    found: LookupResult, state: EffectState
) -> None:
    runtime = runtime_for()
    await unknown_charge(runtime)
    assert await runtime.reconcile_effect("P-7", answering(found), operator="oncall") is state
    await runtime.aclose()


async def test_a_failed_reconciliation_lets_the_charge_be_retried() -> None:
    runtime = runtime_for()
    await unknown_charge(runtime)
    await runtime.reconcile_effect("P-7", answering(LookupResult.NOT_APPLIED), operator="oncall")
    async with runtime.run("pay-again") as ctx:
        retried = await ctx.retry("payment", "charge", CHARGE, effect_id="P-7")
    await runtime.aclose()
    assert retried.state is EffectState.UNKNOWN


async def test_a_lookup_that_proves_nothing_leaves_the_charge_unknown() -> None:
    async def broken(effect_id: str) -> LookupResult:
        raise ConnectionError("provider status API unavailable")

    async def wrong(effect_id: str) -> Any:
        return "maybe"

    runtime = runtime_for()
    await unknown_charge(runtime)
    assert await runtime.reconcile_effect("P-7", broken, operator="oncall") is EffectState.UNKNOWN
    assert await runtime.reconcile_effect("P-7", wrong, operator="oncall") is EffectState.UNKNOWN
    still = await runtime.reconcile_effect("P-7", answering(LookupResult.APPLIED), operator="o")
    await runtime.aclose()
    assert still is EffectState.CONFIRMED


async def test_not_applied_before_the_dispatch_deadline_stays_unknown() -> None:
    runtime = runtime_for(journal=UnsettledJournal())
    await unknown_charge(runtime)
    lookup = answering(LookupResult.NOT_APPLIED)
    assert await runtime.reconcile_effect("P-7", lookup, operator="oncall") is EffectState.UNKNOWN
    await runtime.aclose()


async def test_reconcile_effect_refuses_what_a_lookup_cannot_decide() -> None:
    applied = answering(LookupResult.APPLIED)
    without_lookup = runtime_for(RecoveryMode.NONE)
    await unknown_charge(without_lookup)
    with pytest.raises(EffectIdConflict, match="cannot be reconciled") as wrong_mode:
        await without_lookup.reconcile_effect("P-7", applied, operator="oncall")
    assert wrong_mode.value.state is EffectState.UNKNOWN
    await without_lookup.aclose()
    runtime = runtime_for()
    await unknown_charge(runtime)
    with pytest.raises(SdkError, match="operator must be named"):
        await runtime.reconcile_effect("P-7", applied, operator="")
    with pytest.raises(SdkError, match="lookup must be an async function"):
        await runtime.reconcile_effect("P-7", None, operator="oncall")  # type: ignore[arg-type]
    with pytest.raises(SdkError, match="has no record"):
        await runtime.reconcile_effect("P-8", applied, operator="oncall")
    await runtime.reconcile_effect("P-7", applied, operator="oncall")
    with pytest.raises(EffectIdConflict, match="only an unknown effect can be reconciled"):
        await runtime.reconcile_effect("P-7", applied, operator="oncall")
    await runtime.aclose()
    with pytest.raises(RuntimeClosed):
        await runtime.reconcile_effect("P-7", applied, operator="oncall")
