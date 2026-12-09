from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from weakref import WeakKeyDictionary

from motif.agent.core.audit import AuditEventType
from motif.agent.core.mediation.principal import MAX_DELEGATION_DEPTH
from motif.agent.core.runs.ids import new_id
from motif.agent.sdk.agents.agent_calls import deny
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of
from motif.agent.sdk.errors import RunCapacityExceeded, SdkError
from motif.agent.sdk.execution.lifecycle import RunLifecycle
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.failures import failure_reason

MODULE = "sdk/agents/delegation.py"

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context

PARENT_RUN_ATTRIBUTE = "parent_run"
DELEGATE_UNIT = "delegate"
DELEGATION_NOT_DECLARED = "delegation_not_declared"
DELEGATION_DEPTH_EXCEEDED = "delegation_depth_exceeded"
MAX_RUN_ID_ATTEMPTS = 1000
DELEGATED_RUN_SEPARATOR = "~"


@dataclass
class _Delegations:
    depth: int = 0
    issued: int = 0


_STATE: WeakKeyDictionary[RunLifecycle, _Delegations] = WeakKeyDictionary()


def _state_of(ctx: "Context") -> _Delegations:
    state = _STATE.get(ctx._lifecycle)
    if state is None:
        state = _STATE[ctx._lifecycle] = _Delegations()
    return state


def _free_run_id(ctx: "Context", name: str, state: _Delegations) -> str:
    runtime = ctx._runtime
    for _ in range(MAX_RUN_ID_ATTEMPTS):
        state.issued += 1
        candidate = f"{ctx.run_id}{DELEGATED_RUN_SEPARATOR}{name}.{state.issued}"
        try:
            identity = runtime._claim_run(candidate, principal=ctx.principal, delegated=True)
        except RunCapacityExceeded:
            raise
        except SdkError:
            continue
        runtime._unclaim_run(identity)
        return candidate
    raise SdkError(f"{MODULE}: delegate: {name}: no free run id after retries")


async def _audit_unit(
    ctx: "Context",
    event: AuditEventType,
    unit: Mapping[str, Any],
    attributes: Mapping[str, str],
    reason: str | None = None,
) -> None:
    await ctx._audit(event, reason_code=reason, attributes=attributes, **unit)


async def delegate_run(
    ctx: "Context",
    agent: Callable[..., Awaitable[Any]],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    spec = node_spec_of(agent)
    if spec is None or spec.kind is not NodeKind.AGENT:
        raise SdkError(f"{MODULE}: delegate: {agent!r} is not decorated with @agent")
    state = _state_of(ctx)
    declared = ctx._invocation.delegates_to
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
    await _audit_unit(scoped, AuditEventType.BLOCK_STARTED, unit, attributes)
    try:
        with scoped._trace_scope(operation_id):
            async with ctx._runtime._run_scope(
                run_id,
                ctx.principal,
                DEFAULT_CLOSING_SECONDS,
                attributes={PARENT_RUN_ATTRIBUTE: ctx.run_id},
                delegated=True,
            ) as child:
                _state_of(child).depth = state.depth + 1
                child._call_scopes = ctx._call_scopes
                tracker = ctx._runtime.tracker
                tracker.observe(child._run_id, tracker.current(ctx._run_id))
                try:
                    result = await agent(child, *args, **kwargs)
                finally:
                    tracker.observe(ctx._run_id, tracker.current(child._run_id))
    except BaseException as error:
        await _audit_unit(
            scoped, AuditEventType.BLOCK_FAILED, unit, attributes, failure_reason(error)
        )
        raise
    await _audit_unit(scoped, AuditEventType.BLOCK_COMPLETED, unit, attributes)
    return result
