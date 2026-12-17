from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from motif.agent.core.audit import AuditEventType
from motif.agent.core.mediation.principal import MAX_DELEGATION_DEPTH
from motif.agent.core.runs.ids import new_id
from motif.agent.sdk.agents.agent_calls import deny
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of
from motif.agent.sdk.errors import RunIdActive, SdkError
from motif.agent.sdk.execution.frame import Frame, derived, frame_of
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.execution.scopes import Delegations

MODULE = "sdk/agents/delegation.py"


PARENT_RUN_ATTRIBUTE = "parent_run"
DELEGATE_UNIT = "delegate"
DELEGATION_NOT_DECLARED = "delegation_not_declared"
DELEGATION_DEPTH_EXCEEDED = "delegation_depth_exceeded"
MAX_RUN_ID_ATTEMPTS = 1000
DELEGATED_RUN_SEPARATOR = "~"


def _free_run_id(frame: Frame, name: str, state: Delegations) -> str:
    services = frame.services
    for _ in range(MAX_RUN_ID_ATTEMPTS):
        candidate = f"{frame.run_id}{DELEGATED_RUN_SEPARATOR}{name}.{state.next_child_number()}"
        try:
            identity = services.claim_run(candidate, principal=frame.run.principal, delegated=True)
        except RunIdActive:
            continue
        services.unclaim_run(identity)
        return candidate
    raise SdkError(f"{MODULE}: delegate: {name}: no free run id after retries")


async def delegate_run(
    frame: Frame,
    agent: Callable[..., Awaitable[Any]],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    spec = node_spec_of(agent)
    if spec is None or spec.kind is not NodeKind.AGENT:
        raise SdkError(f"{MODULE}: delegate: {agent!r} is not decorated with @agent")
    state = frame.run.delegations
    declared = frame.invocation.delegates_to
    reason: str | None = None
    if declared is None or spec.node_id not in declared:
        reason = DELEGATION_NOT_DECLARED
    elif state.depth >= MAX_DELEGATION_DEPTH:
        reason = DELEGATION_DEPTH_EXCEEDED
    if reason is not None:
        raise await deny(frame, f"delegate:{spec.node_id}", reason)
    run_id = _free_run_id(frame, spec.name, state)
    operation_id = new_id()
    unit = {"operation_id": operation_id, "parent_operation_id": frame.scope_operation_id}
    attributes = {"unit": DELEGATE_UNIT, "delegate": spec.node_id, "child_run": run_id}
    scoped = frame.scoped(operation_id)
    await scoped.open_run()
    await scoped.audit(AuditEventType.BLOCK_STARTED, attributes=attributes, **unit)
    try:
        with scoped.trace_scope(operation_id):
            async with frame.services.run_scope(
                run_id,
                frame.run.principal,
                DEFAULT_CLOSING_SECONDS,
                attributes={PARENT_RUN_ATTRIBUTE: frame.run_id},
                delegated=True,
            ) as opened:
                child_frame = replace(frame_of(opened), call_scopes=frame.call_scopes)
                child = derived(opened, child_frame)
                child_frame.run.delegations.nest_under(state)
                tracker = frame.services.tracker
                tracker.observe(child_frame.run.key, tracker.current(frame.run.key))
                try:
                    result = await agent(child, *args, **kwargs)
                finally:
                    tracker.observe(frame.run.key, tracker.current(child_frame.run.key))
    except BaseException as error:
        await scoped.audit_failed(error, attributes=attributes, **unit)
        raise
    await scoped.audit(AuditEventType.BLOCK_COMPLETED, attributes=attributes, **unit)
    return result


__all__ = [
    "DELEGATED_RUN_SEPARATOR",
    "delegate_run",
]
