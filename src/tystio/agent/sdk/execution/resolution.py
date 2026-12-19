from collections.abc import Awaitable, Callable, Mapping
from types import MappingProxyType
from typing import Literal

from tystio.agent._internal.runtime.effects.managed import ManagedEffect
from tystio.agent._internal.runtime.effects.slot import EffectSlot
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.effects.errors import IllegalTransition, RetryNotSafe
from tystio.agent.kernel.effects.outcome import Lookup
from tystio.agent.kernel.effects.state import EffectCertainty, EffectState
from tystio.agent.platform.ids import new_id
from tystio.agent.sdk.agents.nodes import route_text
from tystio.agent.sdk.audit.emitter import RUNTIME_RUN_ID, AuditEmitter, OperationAudit
from tystio.agent.sdk.errors import EffectIdConflict, RuntimeClosed, SdkError
from tystio.agent.sdk.execution.unaudited import EffectAuditWriteFailed
from tystio.agent.sdk.failures import failure_reason

MODULE = "sdk/execution/resolution.py"

OPERATOR_RESOLUTION = "operator_resolution"
STATUS_LOOKUP_RECONCILIATION = "status_lookup_reconciliation"
RESOLVE_TARGET = "effect:resolve"
RECONCILE_TARGET = "effect:reconcile"
PAST_TENSE: Mapping[str, str] = MappingProxyType(
    {"resolve_effect": "resolved", "reconcile_effect": "reconciled"}
)
EffectResolution = Literal["confirmed", "failed", "human_review"]
RESOLUTIONS: Mapping[str, EffectState] = MappingProxyType(
    {
        "confirmed": EffectState.CONFIRMED,
        "failed": EffectState.FAILED,
        "human_review": EffectState.HUMAN_REVIEW,
    }
)


def _unchanged(
    api: str, effect_id: str, state: EffectState | None, certainty: EffectCertainty, *, why: str
) -> EffectIdConflict:
    name = "not readable" if state is None else state.value
    return EffectIdConflict(
        f"{MODULE}: {api}: effect '{effect_id}' in state {name} "
        f"(certainty: {certainty.value}) was not changed: {why}",
        effect_id=effect_id,
        state=state,
        certainty=certainty,
    )


def _require_operator(api: str, operator: str, *, closed: bool) -> None:
    if not isinstance(operator, str) or not operator:
        raise SdkError(f"{MODULE}: {api}: operator must be named")
    if closed:
        raise RuntimeClosed(f"{MODULE}: {api}: the runtime is closed; call it on a running one")


async def _unknown_slot(api: str, effects: ManagedEffect, effect_id: str) -> EffectSlot:
    slot = await effects.latest_slot(effect_id)
    if slot.state is None:
        raise SdkError(f"{MODULE}: {api}: effect '{effect_id}' has no record")
    if slot.state is not EffectState.UNKNOWN:
        why = f"only an unknown effect can be {PAST_TENSE[api]}"
        raise _unchanged(api, effect_id, slot.state, slot.certainty, why=why)
    return slot


async def _operator_change(
    effects: ManagedEffect,
    audit: AuditEmitter,
    slot: EffectSlot,
    change: Callable[[], Awaitable[EffectState]],
    *,
    effect_id: str,
    api: str,
    target: str,
    reason: str,
    operator: str,
    decision: EffectState | None,
) -> EffectState:
    meta = await effects.read_journal(lambda journal: journal.meta_of(slot.journal_id))
    operation_id = new_id()
    attributes = {"effect_id": slot.journal_id, "effect_route": route_text(meta.route)}
    await audit.aemit(
        AuditEventType.OPERATION_AUTHORIZED,
        RUNTIME_RUN_ID,
        operation_id=operation_id,
        principal_id=operator,
        target=target,
        decision=decision,
        reason_code=reason,
        attributes=attributes,
    )
    unit = OperationAudit(
        run_id=RUNTIME_RUN_ID,
        operation_id=operation_id,
        parent_operation_id=None,
        agent_id=None,
        node_id=None,
        principal_id=operator,
    )
    with audit.operation(unit):
        try:
            reached = await change()
        except (RetryNotSafe, IllegalTransition) as refused:
            await audit.aemit(
                AuditEventType.OPERATION_FAILED,
                RUNTIME_RUN_ID,
                operation_id=operation_id,
                principal_id=operator,
                target=target,
                reason_code=failure_reason(refused),
                attributes=attributes,
            )
            now = await effects.latest_slot(effect_id)
            raise _unchanged(
                api, effect_id, now.state, now.certainty, why=str(refused)
            ) from refused
    if unit.unrecorded:
        raise EffectAuditWriteFailed(slot.journal_id, reached)
    return reached


async def resolve_effect(
    effects: ManagedEffect,
    audit: AuditEmitter,
    effect_id: str,
    outcome: EffectResolution,
    *,
    operator: str,
    closed: bool,
) -> EffectState:
    """Settles an unknown effect as an operator decided, audited as that operator."""
    target = RESOLUTIONS.get(outcome) if isinstance(outcome, str) else None
    if target is None:
        raise SdkError(f"{MODULE}: resolve_effect: outcome must be one of {sorted(RESOLUTIONS)}")
    _require_operator("resolve_effect", operator, closed=closed)
    slot = await _unknown_slot("resolve_effect", effects, effect_id)

    async def settle() -> EffectState:
        await effects.resolve(effect_id, target)
        return target

    return await _operator_change(
        effects,
        audit,
        slot,
        settle,
        effect_id=effect_id,
        api="resolve_effect",
        target=RESOLVE_TARGET,
        reason=OPERATOR_RESOLUTION,
        operator=operator,
        decision=target,
    )


async def reconcile_effect(
    effects: ManagedEffect,
    audit: AuditEmitter,
    effect_id: str,
    lookup: Lookup,
    *,
    operator: str,
    closed: bool,
) -> EffectState:
    """Settles an unknown status_lookup effect from the provider's answer, audited as operator."""
    if not callable(lookup):
        raise SdkError(f"{MODULE}: reconcile_effect: lookup must be an async function")
    _require_operator("reconcile_effect", operator, closed=closed)
    slot = await _unknown_slot("reconcile_effect", effects, effect_id)
    return await _operator_change(
        effects,
        audit,
        slot,
        lambda: effects.reconcile(slot.journal_id, lookup),
        effect_id=effect_id,
        api="reconcile_effect",
        target=RECONCILE_TARGET,
        reason=STATUS_LOOKUP_RECONCILIATION,
        operator=operator,
        decision=None,
    )


__all__ = ["EffectResolution"]
