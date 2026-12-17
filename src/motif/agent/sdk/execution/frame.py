import asyncio
import copy
import logging
from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from motif.agent.core.assurance.receipt import Receipt
from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.audit import AuditEventType
from motif.agent.core.effects.ids import EffectIds
from motif.agent.core.mediation.kernel import MediationDenied, Operation, Route
from motif.agent.sdk.audit.emitter import (
    RUN_IDENTITY_ATTRIBUTE,
    AuditDecision,
    AuditWriteFailed,
    Outcome,
)
from motif.agent.sdk.audit.observation import ResultKind, ResultObservation
from motif.agent.sdk.execution.scopes import InvocationScope, RunScope
from motif.agent.sdk.execution.unaudited import effect_unaudited
from motif.agent.sdk.failures import failure_reason

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context
    from motif.agent.sdk.execution.services import RuntimeServices

MODULE = "sdk/execution/frame.py"

NODE_SCOPE_DENIAL = "node_scope"

NO_JOURNAL_IDS: Mapping[str, str] = MappingProxyType({})


async def _settled(task: "asyncio.Future[None]") -> None:
    """Waits for the task to finish even when cancelled, then passes the cancellation on."""
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:
                await asyncio.wait((task,))
            except asyncio.CancelledError:
                continue
        if not task.cancelled():
            task.exception()
        raise


def _run_decision(output: Any) -> AuditDecision:
    return output.decision if isinstance(output, ReleaseResult) else Outcome.COMPLETED


# Why: a derived frame is a replaced copy, so each field's lifetime decides whether a
# derivation shares it or replaces it. A new field needs an entry here
# (tests/sdk/test_sdk_context_state.py checks the list against the fields).
# - "run": one object for the whole run; every derivation shares it. State the run owns
#   goes in RunScope, not in a new field.
# - "invocation": shared within an agent invocation; enter_invocation gives the child
#   a fresh InvocationScope and a copy of the receipts list.
# - "scope": an immutable value (or a block's own annotations dict) that a derivation
#   may replace on the child; the parent never sees the change.
STATE_LIFETIMES: Mapping[str, str] = MappingProxyType(
    {
        "services": "run",
        "run": "run",
        "journal_ids": "run",
        "invocation": "invocation",
        "receipts": "invocation",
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
    receipts: list[Receipt] = field(default_factory=list)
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
            invocation=scope or InvocationScope.opened(self.services.max_release_records),
            receipts=list(self.receipts),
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
        """The effect id sequence of ``label`` in this run; every frame of the run shares it."""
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

    async def _close_run(self, output: Any = None, *, failure: str | None = None) -> None:
        lifecycle = self.run.lifecycle
        if lifecycle.finished:
            return
        lifecycle.begin_closing()
        try:
            if failure is not None:
                await self.audit(AuditEventType.RUN_FAILED, reason_code=failure)
            else:
                await self.audit(AuditEventType.RUN_COMPLETED, decision=_run_decision(output))
        except AuditWriteFailed:
            lifecycle.end(recorded=False)
            self.services.retire_run(self.run.identity.key, recorded=False)
            self._release_run_references()
            raise
        lifecycle.end(recorded=True)
        self.services.retire_run(self.run.identity.key, recorded=True)
        self._release_run_references()

    def _release_run_references(self) -> None:
        self.receipts.clear()
        self.run.releases.last = None

    @property
    def release_span(self) -> str:
        return "agent call" if self.isolated else "run"

    def decided_in_run(self, result: ReleaseResult) -> bool:
        return self.run.releases.decided(result)

    def decided_here(self, result: ReleaseResult) -> bool:
        """Released by the scope that decides for this frame, or withheld by the run."""
        if result.decision is not ReleaseDecision.RELEASE or not self.isolated:
            return self.run.releases.decided(result)
        return self.invocation.releases.decided(result)

    def released_in_call(self, digest: str) -> bool:
        return self.invocation.releases.has_released(digest)

    async def finish(
        self,
        closing_seconds: float,
        *,
        failure: str | None = None,
        in_flight: BaseException | None = None,
    ) -> None:
        if await self.drain_to_end(closing_seconds, failure=failure, in_flight=in_flight):
            await self.end_run(self.run.releases.last, failure=failure, in_flight=in_flight)

    async def drain_to_end(
        self,
        closing_seconds: float,
        *,
        failure: str | None = None,
        in_flight: BaseException | None = None,
    ) -> bool:
        """Waits for the run's operations; False when the run had already ended."""
        lifecycle = self.run.lifecycle
        if lifecycle.finished:
            return False
        lifecycle.begin_closing()
        try:
            await lifecycle.drain(closing_seconds)
        except BaseException as error:
            await self.end_run(
                self.run.releases.last,
                failure=failure or failure_reason(error),
                in_flight=in_flight or error,
            )
            raise
        return True

    async def end_run(
        self, output: Any, *, failure: str | None, in_flight: BaseException | None = None
    ) -> None:
        try:
            await _settled(asyncio.ensure_future(self._close_run(output, failure=failure)))
        except AuditWriteFailed as unrecorded:
            kept = effect_unaudited(in_flight, unrecorded)
            if kept is None:
                raise
            raise kept from unrecorded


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
