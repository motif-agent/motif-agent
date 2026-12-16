from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from motif.agent.core.audit import AuditEventType
from motif.agent.core.mediation.principal import MAX_DELEGATION_DEPTH
from motif.agent.core.runs.ids import new_id
from motif.agent.sdk.agents.agent_calls import deny
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of
from motif.agent.sdk.errors import RunIdActive, SdkError
from motif.agent.sdk.execution._internals import invocation_of, run_scope_of, runtime_of
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.execution.scopes import Delegations

MODULE = "sdk/agents/delegation.py"

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context

PARENT_RUN_ATTRIBUTE = "parent_run"
DELEGATE_UNIT = "delegate"
DELEGATION_NOT_DECLARED = "delegation_not_declared"
DELEGATION_DEPTH_EXCEEDED = "delegation_depth_exceeded"
MAX_RUN_ID_ATTEMPTS = 1000
DELEGATED_RUN_SEPARATOR = "~"


def _free_run_id(ctx: "Context", name: str, state: Delegations) -> str:
    runtime = runtime_of(ctx)
    for _ in range(MAX_RUN_ID_ATTEMPTS):
        state.issued += 1
        candidate = f"{ctx.run_id}{DELEGATED_RUN_SEPARATOR}{name}.{state.issued}"
        try:
            identity = runtime._claim_run(candidate, principal=ctx.principal, delegated=True)
        except RunIdActive:
            continue
        runtime._unclaim_run(identity)
        return candidate
    raise SdkError(f"{MODULE}: delegate: {name}: no free run id after retries")


async def delegate_run(
    ctx: "Context",
    agent: Callable[..., Awaitable[Any]],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    spec = node_spec_of(agent)
    if spec is None or spec.kind is not NodeKind.AGENT:
        raise SdkError(f"{MODULE}: delegate: {agent!r} is not decorated with @agent")
    state = run_scope_of(ctx).delegations
    declared = invocation_of(ctx).delegates_to
    reason: str | None = None
    if declared is None or spec.node_id not in declared:
        reason = DELEGATION_NOT_DECLARED
    elif state.depth >= MAX_DELEGATION_DEPTH:
        reason = DELEGATION_DEPTH_EXCEEDED
    if reason is not None:
        raise await deny(ctx, f"delegate:{spec.node_id}", reason)
    run_id = _free_run_id(ctx, spec.name, state)
    operation_id = new_id()
    unit = {"operation_id": operation_id, "parent_operation_id": ctx.scope_operation_id}
    attributes = {"unit": DELEGATE_UNIT, "delegate": spec.node_id, "child_run": run_id}
    scoped = ctx.scoped(operation_id)
    await scoped._open_run()
    await scoped._audit(AuditEventType.BLOCK_STARTED, attributes=attributes, **unit)
    try:
        with scoped._trace_scope(operation_id):
            async with runtime_of(ctx)._run_scope(
                run_id,
                ctx.principal,
                DEFAULT_CLOSING_SECONDS,
                attributes={PARENT_RUN_ATTRIBUTE: ctx.run_id},
                delegated=True,
            ) as child:
                run_scope_of(child).delegations.depth = state.depth + 1
                child._share_call_scopes(ctx)
                tracker = runtime_of(ctx).tracker
                tracker.observe(run_scope_of(child).key, tracker.current(run_scope_of(ctx).key))
                try:
                    result = await agent(child, *args, **kwargs)
                finally:
                    tracker.observe(run_scope_of(ctx).key, tracker.current(run_scope_of(child).key))
    except BaseException as error:
        await scoped._audit_failed(error, attributes=attributes, **unit)
        raise
    await scoped._audit(AuditEventType.BLOCK_COMPLETED, attributes=attributes, **unit)
    return result


__all__ = [
    "DELEGATED_RUN_SEPARATOR",
    "delegate_run",
]
