from collections.abc import Mapping
from types import MappingProxyType
from typing import Literal

from motif.agent._internal.runtime.effects.managed import ManagedEffect
from motif.agent._internal.runtime.runs.ids import new_id
from motif.agent.kernel.audit import AuditEventType
from motif.agent.kernel.effects.errors import IllegalTransition, RetryNotSafe
from motif.agent.kernel.effects.state import EffectCertainty, EffectState
from motif.agent.sdk.agents.nodes import route_text
from motif.agent.sdk.audit.emitter import RUNTIME_RUN_ID, AuditEmitter, OperationAudit
from motif.agent.sdk.errors import EffectIdConflict, RuntimeClosed, SdkError
from motif.agent.sdk.execution.unaudited import EffectAuditWriteFailed
from motif.agent.sdk.failures import failure_reason

MODULE = "sdk/execution/resolution.py"

OPERATOR_RESOLUTION = "operator_resolution"
RESOLVE_TARGET = "effect:resolve"
EffectResolution = Literal["confirmed", "failed", "human_review"]
RESOLUTIONS: Mapping[str, EffectState] = MappingProxyType(
    {
        "confirmed": EffectState.CONFIRMED,
        "failed": EffectState.FAILED,
        "human_review": EffectState.HUMAN_REVIEW,
    }
)


def _unresolvable(
    effect_id: str, state: EffectState | None, why: str, certainty: EffectCertainty
) -> EffectIdConflict:
    name = "not readable" if state is None else state.value
    return EffectIdConflict(
        f"{MODULE}: resolve_effect: effect '{effect_id}' in state {name} "
        f"(certainty: {certainty.value}) was not changed: {why}",
        effect_id=effect_id,
        state=state,
        certainty=certainty,
    )


def _require_resolution(outcome: EffectResolution, operator: str, *, closed: bool) -> EffectState:
    target = RESOLUTIONS.get(outcome) if isinstance(outcome, str) else None
    if target is None:
        raise SdkError(f"{MODULE}: resolve_effect: outcome must be one of {sorted(RESOLUTIONS)}")
    if not isinstance(operator, str) or not operator:
        raise SdkError(f"{MODULE}: resolve_effect: operator must be named")
    if closed:
        raise RuntimeClosed(
            f"{MODULE}: resolve_effect: the runtime is closed; resolve it from a running one"
        )
    return target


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
    target = _require_resolution(outcome, operator, closed=closed)
    slot = await effects.latest_slot(effect_id)
    if slot.state is None:
        raise SdkError(f"{MODULE}: resolve_effect: effect '{effect_id}' has no record")
    if slot.state is not EffectState.UNKNOWN:
        raise _unresolvable(
            effect_id, slot.state, "only an unknown effect can be resolved", slot.certainty
        )
    meta = await effects.read_journal(lambda journal: journal.meta_of(slot.journal_id))
    operation_id = new_id()
    attributes = {"effect_id": slot.journal_id, "effect_route": route_text(meta.route)}
    await audit.aemit(
        AuditEventType.OPERATION_AUTHORIZED,
        RUNTIME_RUN_ID,
        operation_id=operation_id,
        principal_id=operator,
        target=RESOLVE_TARGET,
        decision=target,
        reason_code=OPERATOR_RESOLUTION,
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
            await effects.resolve(effect_id, target)
        except (RetryNotSafe, IllegalTransition) as refused:
            await audit.aemit(
                AuditEventType.OPERATION_FAILED,
                RUNTIME_RUN_ID,
                operation_id=operation_id,
                principal_id=operator,
                target=RESOLVE_TARGET,
                reason_code=failure_reason(refused),
                attributes=attributes,
            )
            now = await effects.latest_slot(effect_id)
            raise _unresolvable(effect_id, now.state, str(refused), now.certainty) from refused
    if unit.unrecorded:
        raise EffectAuditWriteFailed(effect_id, target)
    return target


__all__ = ["EffectResolution"]
