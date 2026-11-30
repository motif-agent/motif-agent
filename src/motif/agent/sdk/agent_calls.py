import uuid
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from motif.agent.core.audit import AuditEventType
from motif.agent.core.kernel import MediationDenied
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.nodes import NodeKind, node_spec_of
from motif.agent.sdk.scopes import InvocationScope

if TYPE_CHECKING:
    from motif.agent.sdk.context import Context

AGENT_NOT_DECLARED = "agent_not_declared"
AGENT_CYCLE = "agent_cycle"
AGENT_DEPTH_EXCEEDED = "agent_depth_exceeded"

type AgentRef = Callable[..., Any] | str


def declared_agents(items: Iterable[AgentRef] | None, option: str) -> frozenset[str] | None:
    if items is None:
        return None
    if isinstance(items, str):
        raise SdkError(f"sdk/agent_calls: {option}: expects a list of agents, not a string")
    node_ids: set[str] = set()
    for item in items:
        if isinstance(item, str) and item:
            node_ids.add(item)
            continue
        spec = None if isinstance(item, str) else node_spec_of(item)
        if spec is None or spec.kind is not NodeKind.AGENT:
            raise SdkError(
                f"sdk/agent_calls: {option}: {item!r} must be an @agent function or a node id"
            )
        node_ids.add(spec.node_id)
    return frozenset(node_ids)


async def deny(ctx: "Context", target: str, reason: str) -> MediationDenied:
    await ctx._audit(
        AuditEventType.OPERATION_DENIED,
        operation_id=uuid.uuid4().hex,
        parent_operation_id=ctx.scope_operation_id,
        target=target,
        reason_code=reason,
    )
    return MediationDenied(reason)


def _violation(ctx: "Context", node_id: str) -> str | None:
    caller = ctx._invocation
    runtime = ctx._runtime
    if caller.calls_agents is not None and node_id not in caller.calls_agents:
        return AGENT_NOT_DECLARED
    if node_id in caller.stack and not runtime.allow_agent_cycles:
        return AGENT_CYCLE
    if len(caller.stack) + 1 > runtime.max_agent_depth:
        return AGENT_DEPTH_EXCEEDED
    return None


async def enter_agent(
    ctx: "Context",
    node_id: str,
    calls_agents: frozenset[str] | None,
    delegates_to: frozenset[str] | None,
) -> InvocationScope:
    reason = _violation(ctx, node_id)
    if reason is not None:
        raise await deny(ctx, f"agent:{node_id}", reason)
    return InvocationScope(
        stack=(*ctx._invocation.stack, node_id),
        calls_agents=calls_agents,
        delegates_to=delegates_to,
    )


def adopt_receipts(parent: "Context", child: "Context") -> None:
    scope = child._invocation
    if scope.last_subject is None:
        return
    destination = parent._invocation
    known = {
        receipt.tag for receipt in (*parent._receipts, *destination.adopted, *destination.stale)
    }
    for receipt in (*scope.issued, *scope.adopted, *scope.stale):
        if receipt.subject_digest != scope.last_subject or receipt.tag in known:
            continue
        known.add(receipt.tag)
        if parent._expired(receipt):
            destination.stale.append(receipt)
        else:
            destination.adopted.append(receipt)
