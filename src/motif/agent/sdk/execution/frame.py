import copy
import logging
from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from motif.agent.kernel.audit import AuditEventType
from motif.agent.kernel.effects.ids import EffectIds
from motif.agent.kernel.operation import MediationDenied, Operation, Route
from motif.agent.kernel.release import ReleaseDecision, ReleaseResult
from motif.agent.platform.ids import new_id
from motif.agent.sdk.audit.emitter import RUN_IDENTITY_ATTRIBUTE, AuditWriteFailed
from motif.agent.sdk.audit.observation import ResultKind, ResultObservation
from motif.agent.sdk.execution.scopes import AGENT_CALL_SPAN, RUN_SPAN, InvocationScope, RunScope
from motif.agent.sdk.execution.unaudited import effect_unaudited
from motif.agent.sdk.failures import failure_reason

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context
    from motif.agent.sdk.execution.services import RuntimeServices

MODULE = "sdk/execution/frame.py"

NODE_SCOPE_DENIAL = "node_scope"

NO_JOURNAL_IDS: Mapping[str, str] = MappingProxyType({})


# Why: a derived frame is a replaced copy, so each field's lifetime decides whether a
# derivation shares it or replaces it. A new field needs an entry here
# (tests/sdk/test_sdk_context_state.py checks the list against the fields).
# - "run": one object for the whole run; every derivation shares it. State the run owns
#   goes in RunScope, not in a new field.
# - "invocation": shared within an agent invocation; enter_invocation gives the child
#   a fresh InvocationScope that starts with a copy of the held receipts.
# - "scope": an immutable value (or a block's own annotations dict) that a derivation
#   may replace on the child; the parent never sees the change.
STATE_LIFETIMES: Mapping[str, str] = MappingProxyType(
    {
        "services": "run",
        "run": "run",
        "journal_ids": "run",
        "invocation": "invocation",
        "isolated": "invocation",
        "nested": "invocation",
        "scope_operation_id": "scope",
        "node_id": "scope",
        "agent_id": "scope",
        "agent_node_id": "scope",
        "annotations": "scope",
        "call_scopes": "scope",
    }
)


@dataclass(frozen=True, eq=False)
class Frame:
    """What one context runs with: its runtime's services, its run, invocation and scope."""

    services: "RuntimeServices"
    run: RunScope
    invocation: InvocationScope
    journal_ids: Mapping[str, str] = NO_JOURNAL_IDS
    isolated: bool = False
    nested: bool = False
    scope_operation_id: str | None = None
    node_id: str | None = None
    agent_id: str | None = None
    agent_node_id: str | None = None
    annotations: dict[str, str] | None = None
    call_scopes: tuple[frozenset[Route], ...] = ()

    def _replaced(self, **changes: Any) -> Self:
        # Why: a derivation runs on every block and agent call; copying the field dict is
        # several times faster than dataclasses.replace, which re-runs __init__.
        child = object.__new__(type(self))
        child.__dict__.update(self.__dict__, **changes)
        return child

    @property
    def run_id(self) -> str:
        return self.run.identity.external.external_id

    def scoped(self, operation_id: str, *, node_id: str | None = None) -> Self:
        if node_id is None:
            return self._replaced(scope_operation_id=operation_id)
        return self._replaced(scope_operation_id=operation_id, node_id=node_id)

    def for_agent(self, agent_id: str, *, node_id: str | None = None) -> Self:
        if node_id is None:
            return self._replaced(agent_id=agent_id)
        return self._replaced(agent_id=agent_id, node_id=node_id, agent_node_id=node_id)

    def enter_invocation(self, scope: InvocationScope | None = None) -> Self:
        isolated = self.services.policy_scope == "agent"
        return self._replaced(
            nested=isolated and self.isolated,
            isolated=isolated,
            invocation=scope
            or InvocationScope.opened(self.services.max_release_records, held=self.invocation.held),
        )

    def within(self, calls: frozenset[Route] | None) -> Self:
        if calls is None:
            return self
        return self._replaced(call_scopes=(*self.call_scopes, calls))

    def collecting(self, annotations: dict[str, str]) -> Self:
        return self._replaced(annotations=annotations)

    def sharing_call_scopes(self, caller: "Frame") -> Self:
        return self._replaced(call_scopes=caller.call_scopes)

    def journaling(self, journal_ids: Mapping[str, str]) -> Self:
        return self._replaced(journal_ids=journal_ids)

    def outside_call_scopes(self) -> Self:
        return self._replaced(call_scopes=())

    def at_node(self, node_id: str) -> Self:
        return self._replaced(node_id=node_id)

    def effect_ids(self, label: str) -> EffectIds:
        sequences = self.run.effect_ids
        found = sequences.get(label)
        if found is None:
            run_key = self.run.identity.key if self.services.effect_journal_volatile else None
            found = sequences.setdefault(label, EffectIds(self.run_id, label, run_key=run_key))
        return found

    def journal_effect_id(self, effect_id: str) -> str:
        return self.journal_ids.get(effect_id, effect_id)

    def require_in_scope(self, operation: Operation) -> None:
        if not self.in_scope(operation):
            raise MediationDenied(NODE_SCOPE_DENIAL)

    def in_scope(self, operation: Operation) -> bool:
        return all(operation.route in scope for scope in self.call_scopes)

    def lease(self) -> AbstractContextManager[None]:
        return self.run.lifecycle.lease()

    def require_active(self) -> None:
        self.run.lifecycle.require_active()

    def observe_result(self, kind: ResultKind, value: Any, **fields: Any) -> None:
        for observer in self.services.result_observers:
            try:
                observation = ResultObservation(
                    kind,
                    self.run_id,
                    copy.deepcopy(value),
                    agent_id=self.agent_id,
                    node_id=self.node_id,
                    **fields,
                )
                observer.observe_result(observation)
            except Exception:
                logging.getLogger(__name__).warning(
                    f"{MODULE}: result observer failed", exc_info=True
                )

    def trace_scope(self, unit_id: str | None = None) -> AbstractContextManager[None]:
        return self.services.audit.trace_scope(self.run_id, unit_id or self.run_id)

    async def deny(self, target: str, reason: str) -> MediationDenied:
        """Audits a refusal the sdk decides itself and returns the error to raise."""
        await self.audit(
            AuditEventType.OPERATION_DENIED,
            operation_id=new_id(),
            parent_operation_id=self.scope_operation_id,
            target=target,
            reason_code=reason,
        )
        return MediationDenied(reason)

    async def audit(self, event_type: AuditEventType, **fields: Any) -> None:
        if event_type is not AuditEventType.RUN_STARTED:
            await self.open_run()
        fields["attributes"] = {
            **(fields.get("attributes") or {}),
            RUN_IDENTITY_ATTRIBUTE: self.run.identity.trail_text,
        }
        await self.services.audit.aemit(
            event_type,
            self.run_id,
            agent_id=self.agent_id,
            principal_id=self.run.principal.requester.id,
            node_id=self.node_id,
            **fields,
        )

    async def audit_failed(self, error: BaseException, **fields: Any) -> None:
        """Records BLOCK_FAILED; if that write fails, an effect error in flight is kept."""
        try:
            await self.audit(
                AuditEventType.BLOCK_FAILED, reason_code=failure_reason(error), **fields
            )
        except AuditWriteFailed as unrecorded:
            kept = effect_unaudited(error, unrecorded)
            if kept is None:
                raise
            raise kept from unrecorded

    async def open_run(self, attributes: Mapping[str, str] | None = None) -> bool:
        run_audit = self.run.audit
        async with run_audit.opening:
            if run_audit.started:
                return False
            # Why: set only after RUN_STARTED is written, under the lock: concurrent branches
            # wait for it, and a failed write is tried again instead of skipped.
            await self.audit(AuditEventType.RUN_STARTED, attributes=attributes)
            run_audit.started = True
            return True

    @property
    def release_span(self) -> str:
        return AGENT_CALL_SPAN if self.isolated else RUN_SPAN

    @property
    def last_release(self) -> ReleaseResult | None:
        releases = self.invocation.releases if self.isolated else self.run.releases
        return releases.last

    def decided_in_run(self, result: ReleaseResult) -> bool:
        return self.run.releases.decided(result)

    def decided_here(self, result: ReleaseResult) -> bool:
        """Released by the scope that decides for this frame, or withheld by the run."""
        if result.decision is not ReleaseDecision.RELEASE or not self.isolated:
            return self.run.releases.decided(result)
        return self.invocation.releases.decided(result)

    def released_in_call(self, digest: str) -> bool:
        return self.invocation.releases.has_released(digest)


def frame_of(context: "Context") -> Frame:
    return context._frame


def derived[C: Context](context: C, frame: Frame) -> C:
    child = copy.copy(context)
    child._frame = frame
    return child


__all__ = [
    "Frame",
    "NODE_SCOPE_DENIAL",
    "STATE_LIFETIMES",
    "derived",
    "frame_of",
]
