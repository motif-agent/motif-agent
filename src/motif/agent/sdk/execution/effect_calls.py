from collections.abc import Awaitable, Callable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from motif.agent.core.audit import AuditEventType
from motif.agent.core.digest import Snapshot, exact_json, snapshot_of
from motif.agent.core.effects.errors import RetryNotSafe, RetryRefusal
from motif.agent.core.effects.ids import RESERVED_EFFECT_PREFIXES, GeneratedEffectId
from motif.agent.core.effects.outcome import EffectOutcome
from motif.agent.core.effects.state import EffectState
from motif.agent.core.mediation.kernel import MediationDenied, Operation, OperationKind
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.runs.ids import new_id
from motif.agent.sdk.agents.nodes import route_text
from motif.agent.sdk.agents.tool_keys import accepted_effect_id, tool_effect_id
from motif.agent.sdk.audit.emitter import AuditWriteFailed, OperationAudit
from motif.agent.sdk.errors import EffectIdConflict, SdkError
from motif.agent.sdk.execution.frame import NODE_SCOPE_DENIAL, Frame, frame_of
from motif.agent.sdk.execution.unaudited import EffectAuditWriteFailed, effect_unaudited
from motif.agent.sdk.failures import failure_reason

if TYPE_CHECKING:
    from motif.agent.sdk.agents.registered import Registered

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context

MODULE = "sdk/execution/effect_calls.py"

EFFECT_FAILED = "effect_failed"

UNKNOWN_OUTCOME = "unknown_outcome"

EFFECT_RETRY_ATTRIBUTE = "effect_retry"

RETRY_REFUSAL_REASONS: Mapping[RetryRefusal, str] = MappingProxyType(
    {
        RetryRefusal.NO_RECORD: "it has no record; start it with ctx.call",
        RetryRefusal.STATE: (
            "a retry needs state failed, or state unknown with recovery idempotent_key; "
            "settle an unknown effect with runtime.resolve_effect"
        ),
        RetryRefusal.INTENT_CHANGED: (
            "the route or value differs from the recorded intent; retry with the same "
            "route and arguments"
        ),
        RetryRefusal.IN_FLIGHT: "it may still be in flight until its dispatch deadline",
    }
)


def _retried_effect_id(effect_id: str) -> str:
    if isinstance(effect_id, str) and effect_id.startswith(RESERVED_EFFECT_PREFIXES):
        return accepted_effect_id(MODULE, GeneratedEffectId(effect_id))
    return accepted_effect_id(MODULE, effect_id)


def operation_of(
    ctx: "Context", kind: OperationKind, resource: str, action: str, *, payload: Snapshot
) -> Operation:
    frame = frame_of(ctx)
    return Operation(
        kind=kind,
        principal=frame.run.principal,
        resource=resource,
        action=action,
        payload_digest=payload.digest,
        run_id=frame.run.key,
        operation_id=new_id(),
        parent_operation_id=frame.scope_operation_id,
    )


def operation_audit(frame: Frame, operation: Operation) -> OperationAudit:
    return OperationAudit(
        run_id=frame.run_id,
        operation_id=operation.operation_id,
        parent_operation_id=operation.parent_operation_id,
        agent_id=frame.agent_id,
        node_id=frame.node_id,
        principal_id=frame.run.principal.requester.id,
        run_identity=frame.run.identity.trail_text,
    )


async def refuse_out_of_scope(ctx: "Context", operation: Operation, effect_id: str) -> None:
    if frame_of(ctx).in_scope(operation):
        return

    async def refuse() -> EffectOutcome:
        raise MediationDenied(NODE_SCOPE_DENIAL)

    await audited_effect(ctx, operation, effect_id, refuse)


async def require_permission(ctx: "Context", permission: Permission) -> None:
    frame = frame_of(ctx)
    operation = operation_of(
        ctx,
        OperationKind.INVOKE,
        permission.resource,
        permission.action,
        payload=snapshot_of(None),
    )
    denial = frame.services.permission_denial(operation)
    if denial is None:
        return
    await frame.audit(
        AuditEventType.OPERATION_DENIED,
        operation_id=operation.operation_id,
        parent_operation_id=operation.parent_operation_id,
        target=f"permission:{permission.resource}.{permission.action}",
        reason_code=denial,
    )
    raise MediationDenied(denial)


async def audit_operation(
    ctx: "Context",
    event_type: AuditEventType,
    operation: Operation,
    *,
    reason_code: str | None = None,
    attributes: Mapping[str, str] | None = None,
    replayed: bool = False,
) -> None:
    await frame_of(ctx).audit(
        event_type,
        operation_id=operation.operation_id,
        parent_operation_id=operation.parent_operation_id,
        target=route_text(operation.route),
        reason_code=reason_code,
        attributes=attributes,
        replayed=replayed,
    )


async def audit_effect_outcome(
    ctx: "Context",
    operation: Operation,
    outcome: EffectOutcome,
    effect_id: str,
    *,
    replayed: bool,
    retried: bool = False,
) -> None:
    attributes = {"effect_id": effect_id, "effect_state": outcome.state.value}
    if retried:
        attributes[EFFECT_RETRY_ATTRIBUTE] = "true"
    if outcome.state is EffectState.CONFIRMED:
        await audit_operation(
            ctx,
            AuditEventType.OPERATION_COMPLETED,
            operation,
            attributes=attributes,
            replayed=replayed,
        )
        return
    reason = {EffectState.FAILED: EFFECT_FAILED, EffectState.UNKNOWN: UNKNOWN_OUTCOME}.get(
        outcome.state, outcome.state.value
    )
    await audit_operation(
        ctx,
        AuditEventType.OPERATION_FAILED,
        operation,
        reason_code=reason,
        attributes=attributes,
        replayed=replayed,
    )


async def call_requested(
    ctx: "Context", resource: str, action: str, value: Any, *, effect_id: str
) -> EffectOutcome:
    """Dispatch a call whose value and effect id ``call_request`` already settled."""
    effect_id = accepted_effect_id(MODULE, effect_id)
    payload = snapshot_of(value)
    operation = operation_of(ctx, OperationKind.TOOL_CALL, resource, action, payload=payload)
    frame = frame_of(ctx)
    effects = frame.services.effects

    async def dispatch() -> EffectOutcome:
        frame.require_in_scope(operation)
        return await effects.run(operation, payload, effect_id=effect_id)

    return await audited_effect(ctx, operation, effect_id, dispatch)


def call_request(
    ctx: "Context", resource: str, action: str, value: Any, *, effect_id: str | None
) -> tuple[Any, str]:
    """The recorded value and effect id of a call; every call path goes through here."""
    registered = registered_tool(ctx, resource, action)
    if registered is not None:
        value = tool_arguments(ctx, registered, value)
        if effect_id is None:
            effect_id = tool_effect_id(ctx, registered, value, module=MODULE)
    if effect_id is None:
        raise SdkError(
            f"{MODULE}: call: {resource}.{action} is not a registered tool; pass effect_id="
        )
    accepted_effect_id(MODULE, effect_id)
    return value, effect_id


def registered_tool(ctx: "Context", resource: str, action: str) -> "Registered[..., Any] | None":
    for registered in frame_of(ctx).services.components.registered:
        if registered.route[1:] == (resource, action):
            return registered
    return None


def tool_arguments(
    ctx: "Context", registered: "Registered[..., Any]", value: Any
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        _, resource, action = registered.route
        raise SdkError(
            f"{MODULE}: call: {resource}.{action} is a registered tool; pass its arguments "
            "as a dict by parameter name"
        )
    return registered.arguments((), value, module=MODULE)


async def audited_effect(
    ctx: "Context",
    operation: Operation,
    effect_id: str,
    dispatch: Callable[[], Awaitable[EffectOutcome]],
    *,
    retried: bool = False,
) -> EffectOutcome:
    frame = frame_of(ctx)
    await frame.open_run()
    attributes = {"effect_id": effect_id}
    if retried:
        attributes[EFFECT_RETRY_ATTRIBUTE] = "true"
    frame.run.effects_reached.add(effect_id)
    with frame.services.audit.operation(operation_audit(frame, operation)) as unit:
        try:
            outcome = await dispatch()
        except MediationDenied as denial:
            await audit_operation(
                ctx,
                AuditEventType.OPERATION_DENIED,
                operation,
                reason_code=denial.reason,
                attributes=attributes,
            )
            raise
        except AuditWriteFailed:
            raise
        except BaseException as error:
            try:
                await audit_operation(
                    ctx,
                    AuditEventType.OPERATION_FAILED,
                    operation,
                    reason_code=failure_reason(error),
                    attributes=attributes,
                )
            except AuditWriteFailed as unrecorded:
                kept = effect_unaudited(error, unrecorded)
                if kept is None:
                    raise
                raise kept from unrecorded
            raise
    try:
        await audit_effect_outcome(
            ctx, operation, outcome, effect_id, replayed=False, retried=retried
        )
    except AuditWriteFailed as unrecorded:
        raise EffectAuditWriteFailed(effect_id, outcome.state) from unrecorded
    if unit.unrecorded:
        raise EffectAuditWriteFailed(effect_id, outcome.state, "a transition was not recorded")
    return outcome


async def retry_call(
    ctx: "Context", resource: str, action: str, value: Any, *, effect_id: str
) -> EffectOutcome:
    effect_id = _retried_effect_id(effect_id)
    registered = registered_tool(ctx, resource, action)
    if registered is not None:
        value = tool_arguments(ctx, registered, value)
    payload = snapshot_of(value)
    operation = operation_of(ctx, OperationKind.TOOL_CALL, resource, action, payload=payload)
    frame = frame_of(ctx)
    effects = frame.services.effects

    async def redispatch() -> EffectOutcome:
        frame.require_in_scope(operation)
        slot = await effects.latest_slot(frame.journal_effect_id(effect_id))
        journal_id, state = slot.journal_id, slot.state
        if state is None:
            raise SdkError(
                f"{MODULE}: retry: effect '{effect_id}' has no record to "
                "retry; start it with ctx.call"
            )
        try:
            return await effects.retry(operation, payload, effect_id=journal_id)
        except RetryNotSafe as refused:
            raise EffectIdConflict(
                f"{MODULE}: retry: effect '{effect_id}' in state {state.value} "
                f"(certainty: {slot.certainty.value}) is not safe to retry: "
                f"{RETRY_REFUSAL_REASONS[refused.refusal]}",
                effect_id=effect_id,
                state=state,
                certainty=slot.certainty.value,
            ) from refused

    return await audited_effect(ctx, operation, effect_id, redispatch, retried=True)


async def invoke_operation(
    ctx: "Context", kind: OperationKind, resource: str, action: str, *, value: Any
) -> Any:
    if kind is OperationKind.TOOL_CALL:
        raise SdkError(
            f"{MODULE}: invoke: tool call '{resource}.{action}' is not journaled "
            "through invoke; use ctx.call with an effect_id"
        )
    payload = snapshot_of(value)
    operation = operation_of(ctx, kind, resource, action, payload=payload)
    frame = frame_of(ctx)
    kernel = frame.services.kernel
    await frame.open_run()
    with frame.services.audit.operation(operation_audit(frame, operation)):
        try:
            frame.require_in_scope(operation)
            permit = kernel.authorize(operation)
            content = await kernel.execute(permit.permit_id, payload)
        except MediationDenied as denial:
            await audit_operation(
                ctx, AuditEventType.OPERATION_DENIED, operation, reason_code=denial.reason
            )
            raise
        except BaseException as error:
            await audit_operation(
                ctx, AuditEventType.OPERATION_FAILED, operation, reason_code=failure_reason(error)
            )
            raise
    await audit_operation(ctx, AuditEventType.OPERATION_COMPLETED, operation)
    return exact_json(content)


__all__ = [
    "audit_effect_outcome",
    "audited_effect",
    "call_request",
    "call_requested",
    "invoke_operation",
    "operation_of",
    "refuse_out_of_scope",
    "require_permission",
    "retry_call",
]
