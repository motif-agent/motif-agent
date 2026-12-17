import copy
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.audit import AuditEventType
from motif.agent.core.digest import digest_of_bytes
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.core.runs.ids import new_id
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.scopes import InvocationScope, ReleaseLedger
from motif.agent.sdk.release.verification import is_expired

MODULE = "sdk/agents/agent_calls.py"

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context

AGENT_NOT_DECLARED = "agent_not_declared"
AGENT_CYCLE = "agent_cycle"
AGENT_DEPTH_EXCEEDED = "agent_depth_exceeded"
MAX_RESULT_DEPTH = 64

type AgentRef = Callable[..., Any] | str


def declared_agents(items: Iterable[AgentRef] | None, option: str) -> frozenset[str] | None:
    if items is None:
        return None
    if isinstance(items, str):
        raise SdkError(f"{MODULE}: {option}: expects a list of agents, not a string")
    node_ids: set[str] = set()
    for item in items:
        if isinstance(item, str) and item:
            node_ids.add(item)
            continue
        spec = None if isinstance(item, str) else node_spec_of(item)
        if spec is None or spec.kind is not NodeKind.AGENT:
            raise SdkError(f"{MODULE}: {option}: {item!r} must be an @agent function or a node id")
        node_ids.add(spec.node_id)
    return frozenset(node_ids)


async def deny(ctx: "Context", target: str, reason: str) -> MediationDenied:
    await frame_of(ctx).audit(
        AuditEventType.OPERATION_DENIED,
        operation_id=new_id(),
        parent_operation_id=ctx.scope_operation_id,
        target=target,
        reason_code=reason,
    )
    return MediationDenied(reason)


def _violation(ctx: "Context", node_id: str) -> str | None:
    frame = frame_of(ctx)
    caller = frame.invocation
    services = frame.services
    if caller.calls_agents is not None and node_id not in caller.calls_agents:
        return AGENT_NOT_DECLARED
    if node_id in caller.stack and not services.allow_agent_cycles:
        return AGENT_CYCLE
    if len(caller.stack) + 1 > services.max_agent_depth:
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
    frame = frame_of(ctx)
    return InvocationScope(
        stack=(*frame.invocation.stack, node_id),
        releases=ReleaseLedger(frame.services.max_release_records),
        calls_agents=calls_agents,
        delegates_to=delegates_to,
    )


def adopt_receipts(parent: "Context", child: "Context") -> None:
    scope = frame_of(child).invocation
    subject = scope.last_subject
    if subject is None:
        return
    parent_frame = frame_of(parent)
    destination = parent_frame.invocation
    for shelf in (scope.issued, scope.adopted, scope.stale):
        for receipt in shelf.about(subject):
            if is_expired(parent_frame.services, receipt):
                destination.adopted.discard(receipt)
                destination.stale.add(receipt)
            else:
                destination.adopted.add(receipt)


class _OwnReleases:
    def __init__(self, ctx: "Context") -> None:
        self._ctx = ctx
        self._judged: dict[str, ReleaseResult] = {}
        self._open: set[int] = set()

    async def of(self, value: Any, *, depth: int = 0) -> Any:
        if isinstance(value, ReleaseResult):
            return await self._own(value)
        if not isinstance(value, list | tuple | dict) or id(value) in self._open:
            return value
        if depth >= MAX_RESULT_DEPTH:
            raise SdkError(
                f"{MODULE}: agent result: nested deeper than "
                f"{MAX_RESULT_DEPTH} containers; it cannot be checked for release results"
            )
        self._open.add(id(value))
        try:
            if isinstance(value, dict):
                return await self._mapping(value, depth)
            return await self._sequence(value, depth)
        finally:
            self._open.discard(id(value))

    async def _mapping(self, value: dict[Any, Any], depth: int) -> Any:
        items = {key: await self.of(item, depth=depth + 1) for key, item in value.items()}
        if all(items[key] is item for key, item in value.items()):
            return value
        rebuilt = copy.copy(value)
        rebuilt.update(items)
        return rebuilt

    async def _sequence(self, value: list[Any] | tuple[Any, ...], depth: int) -> Any:
        items = [await self.of(item, depth=depth + 1) for item in value]
        if all(new is old for new, old in zip(items, value, strict=True)):
            return value
        if isinstance(value, list):
            rebuilt = copy.copy(value)
            rebuilt[:] = items
            return rebuilt
        if type(value) is tuple:
            return tuple(items)
        return type(value)(*items) if hasattr(value, "_fields") else type(value)(items)

    async def _own(self, result: ReleaseResult) -> ReleaseResult:
        if result.decision is not ReleaseDecision.RELEASE or result.content is None:
            return result
        digest = digest_of_bytes(result.content)
        if frame_of(self._ctx).released_in_call(digest):
            return result
        if digest not in self._judged:
            self._judged[digest] = await self._ctx.release(result.value)
        return self._judged[digest]


async def own_releases(ctx: "Context", value: Any) -> Any:
    return await _OwnReleases(ctx).of(value)


class UnreleasedReturn(SdkError): ...


class _ReleasedOnly:
    def __init__(self, ctx: "Context", node_id: str, *, decides_itself: bool) -> None:
        self._ctx = ctx
        self._node_id = node_id
        self._decides_itself = decides_itself
        self._open: set[int] = set()

    def _refuse(self, what: str) -> UnreleasedReturn:
        return UnreleasedReturn(
            f"{MODULE}: agent '{self._node_id}': require_released_returns is on "
            f"and the agent returned {what}; return the ReleaseResult from ctx.release, "
            "None, or a list, tuple or dict holding only those"
        )

    def check(self, value: Any, *, depth: int = 0) -> None:
        if value is None:
            return
        if isinstance(value, ReleaseResult):
            self._decided_here(value)
            return
        if not isinstance(value, list | tuple | dict):
            raise self._refuse(f"a {type(value).__name__} that did not pass ctx.release")
        if id(value) in self._open:
            return
        if depth >= MAX_RESULT_DEPTH:
            raise self._refuse(f"a result nested deeper than {MAX_RESULT_DEPTH} containers")
        if isinstance(value, dict):
            self._field_names(value)
        self._open.add(id(value))
        try:
            for item in value.values() if isinstance(value, dict) else value:
                self.check(item, depth=depth + 1)
        finally:
            self._open.discard(id(value))

    def _field_names(self, value: dict[Any, Any]) -> None:
        """A dict key must be text; keys are the caller's field names and are not verified."""
        # Why: verifying keys would need a schema the agent does not declare, and a narrower
        # rule (identifier-shaped keys) still passes data such as 'ssn_123456789'. Keys are
        # therefore documented as unverified; only a non-text key, never a field name, is refused.
        if not all(isinstance(key, str) for key in value):
            raise self._refuse("a dict key that is not text")

    def _decided_here(self, result: ReleaseResult) -> None:
        withheld = result.decision is not ReleaseDecision.RELEASE
        if withheld and result.content is not None:
            raise self._refuse("a withheld ReleaseResult that carries content")
        frame = frame_of(self._ctx)
        if self._decides_itself:
            decided, span = frame.decided_here(result), frame.release_span
        else:
            decided, span = frame.decided_in_run(result), "run"
        if decided:
            return
        if withheld:
            raise self._refuse("a withheld ReleaseResult that this run did not decide")
        raise self._refuse(f"a ReleaseResult that this {span} did not decide")


def require_released_return(
    ctx: "Context", node_id: str, value: Any, *, decides_itself: bool
) -> None:
    """Refuse a return that did not pass ctx.release; an agent without requires may forward any."""
    _ReleasedOnly(ctx, node_id, decides_itself=decides_itself).check(value)


__all__ = [
    "AgentRef",
    "MAX_RESULT_DEPTH",
    "UnreleasedReturn",
    "adopt_receipts",
    "declared_agents",
    "deny",
    "enter_agent",
    "own_releases",
    "require_released_return",
]
