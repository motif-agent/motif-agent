import asyncio
import copy
import functools
import logging
import re
from collections.abc import (
    Awaitable,
    Callable,
    Coroutine,
    Mapping,
    Sequence,
)
from contextlib import AbstractContextManager
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Concatenate, Self

from motif.agent.core.assurance.receipt import (
    Receipt,
    ReceiptSetRefused,
    Verdict,
    Verifier,
)
from motif.agent.core.assurance.release import (
    UNAUTHENTICATED_REASON_PREFIX,
    ReleaseDecision,
    ReleasePolicy,
    ReleaseResult,
)
from motif.agent.core.audit import AuditEventType
from motif.agent.core.digest import Snapshot, exact_json, snapshot_of
from motif.agent.core.effects.errors import RetryNotSafe
from motif.agent.core.effects.ids import RESERVED_EFFECT_PREFIXES, EffectIds, GeneratedEffectId
from motif.agent.core.effects.outcome import EffectOutcome
from motif.agent.core.effects.state import EffectState
from motif.agent.core.mediation.kernel import (
    MediationDenied,
    Operation,
    OperationKind,
    Route,
)
from motif.agent.core.mediation.labels import (
    LabelError,
    SecurityLabel,
    SignedLabel,
)
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.runs.ids import new_id
from motif.agent.core.runs.run_identity import (
    RunIdentity,
)
from motif.agent.sdk.agents.delegation import delegate_run
from motif.agent.sdk.agents.nodes import route_text
from motif.agent.sdk.agents.tool_keys import accepted_effect_id, tool_effect_id
from motif.agent.sdk.audit.emitter import (
    AUDIT_UNAVAILABLE,
    RUN_IDENTITY_ATTRIBUTE,
    AuditDecision,
    AuditWriteFailed,
    OperationAudit,
    Outcome,
)
from motif.agent.sdk.audit.observation import ResultKind, ResultObservation
from motif.agent.sdk.errors import EffectError, EffectIdConflict, SdkError, certainty_of_state
from motif.agent.sdk.execution.adapters import MODEL_ACTION
from motif.agent.sdk.execution.parallel import run_bounded, run_parallel
from motif.agent.sdk.execution.scopes import InvocationScope, ReleaseLedger, RunScope
from motif.agent.sdk.failures import failure_reason
from motif.agent.sdk.release.verification import (
    MAX_RELEASE_EVALUATIONS,
    POLICY_CHANGED,
    RELEASE_TARGET,
    ReleaseJudgement,
    blocked_by,
    combine_verdicts,
    declared_context,
    is_expired,
    is_shortfall,
    is_superseded,
    released_unenforced,
    uncovered_verifiers,
)

MODULE = "sdk/execution/context.py"

if TYPE_CHECKING:
    from motif.agent.sdk.agents.decorators import Registered
    from motif.agent.sdk.execution.runtime import Runtime


EFFECT_FAILED = "effect_failed"
UNKNOWN_OUTCOME = "unknown_outcome"
ENFORCED_ATTRIBUTE = "enforced"
ENTRY_ATTRIBUTE = "entry"
ANNOTATION_CODE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
MAX_BLOCK_ANNOTATIONS = 8
RESERVED_ANNOTATIONS = frozenset({"role"})
NODE_SCOPE_DENIAL = "node_scope"
EFFECT_RETRY_ATTRIBUTE = "effect_retry"


class EffectAuditWriteFailed(AuditWriteFailed, EffectError):
    def __init__(
        self,
        effect_id: str,
        state: EffectState | None,
        missing: str = "the audit sink did not record it",
    ) -> None:
        name = "not readable" if state is None else state.value
        super().__init__(
            f"{MODULE}: audit: effect '{effect_id}' reached state {name} "
            f"(certainty: {certainty_of_state(state)}) but {missing}; the journal holds the effect "
            "state; do not retry before inspecting it"
        )
        self.effect_id = effect_id
        self.state = state


def effect_unaudited(
    in_flight: BaseException | None, failure: AuditWriteFailed
) -> EffectAuditWriteFailed | None:
    if isinstance(failure, EffectError) or not isinstance(in_flight, EffectError):
        return None
    if in_flight.effect_id is None:
        return None
    return EffectAuditWriteFailed(in_flight.effect_id, in_flight.state)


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


def _retried_effect_id(effect_id: str) -> str:
    if isinstance(effect_id, str) and effect_id.startswith(RESERVED_EFFECT_PREFIXES):
        return accepted_effect_id(MODULE, GeneratedEffectId(effect_id))
    return accepted_effect_id(MODULE, effect_id)


def leased[C: Context, **P, R](
    method: Callable[Concatenate[C, P], Coroutine[Any, Any, R]],
) -> Callable[Concatenate[C, P], Coroutine[Any, Any, R]]:
    async def guarded(self: C, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._run.lifecycle.lease():
            return await method(self, *args, **kwargs)

    functools.update_wrapper(guarded, method)
    return guarded


def _active[**P, R](
    method: Callable[Concatenate["Context", P], R],
) -> Callable[Concatenate["Context", P], R]:
    def guarded(self: "Context", /, *args: P.args, **kwargs: P.kwargs) -> R:
        self._require_active()
        return method(self, *args, **kwargs)

    functools.update_wrapper(guarded, method)
    return guarded


def _run_decision(output: Any) -> AuditDecision:
    return output.decision if isinstance(output, ReleaseResult) else Outcome.COMPLETED


# Why: derived contexts are shallow copies, so each field's lifetime decides whether a
# derivation shares it or replaces it. A new field needs an entry here
# (tests/sdk/test_sdk_context_state.py checks the list against __init__).
# - "run": one object for the whole run; every derivation shares it. State the run owns
#   goes in RunScope, not in a new field.
# - "invocation": shared within an agent invocation; _enter_invocation gives the child
#   a fresh InvocationScope and a copy of the receipts list.
# - "scope": an immutable value (or a block's own annotations dict) that a derivation
#   may replace on the child; the parent never sees the change.
_STATE_LIFETIMES: Mapping[str, str] = MappingProxyType(
    {
        "_runtime": "run",
        "_run": "run",
        "_invocation": "invocation",
        "_receipts": "invocation",
        "_isolated": "invocation",
        "_nested": "invocation",
        "_scope_operation_id": "scope",
        "_node_id": "scope",
        "_agent_id": "scope",
        "_agent_node_id": "scope",
        "_annotations": "scope",
        "_call_scopes": "scope",
    }
)


class Context:
    def __init__(
        self, runtime: "Runtime", identity: RunIdentity, principal: PrincipalContext
    ) -> None:
        self._runtime = runtime
        self._run = RunScope(identity, principal, max_release_records=runtime.max_release_records)
        self._receipts: list[Receipt] = []
        self._scope_operation_id: str | None = None
        self._node_id: str | None = None
        self._agent_id: str | None = None
        self._agent_node_id: str | None = None
        self._annotations: dict[str, str] | None = None
        self._call_scopes: tuple[frozenset[Route], ...] = ()
        self._invocation = InvocationScope(releases=ReleaseLedger(runtime.max_release_records))
        self._isolated = False
        self._nested = False

    @property
    def effects_reached(self) -> frozenset[str]:
        return frozenset(self._run.effects_reached)

    @property
    def run_id(self) -> str:
        return self._run.identity.external.external_id

    @property
    def last_release(self) -> ReleaseResult | None:
        if self._isolated:
            return self._invocation.releases.last
        return self._run.releases.last

    def effect_ids(self, label: str) -> EffectIds:
        """The effect id sequence of ``label`` in this run; every context of the run shares it."""
        sequences = self._run.effect_ids
        found = sequences.get(label)
        if found is None:
            run_key = self._run.identity.key if self._runtime.effect_journal_volatile else None
            found = sequences.setdefault(label, EffectIds(self.run_id, label, run_key=run_key))
        return found

    @property
    def principal(self) -> PrincipalContext:
        return self._run.principal

    @property
    def scope_operation_id(self) -> str | None:
        return self._scope_operation_id

    @property
    def node_id(self) -> str | None:
        return self._node_id

    @property
    def agent_id(self) -> str | None:
        return self._agent_id

    def scoped(self, operation_id: str, *, node_id: str | None = None) -> Self:
        if not operation_id:
            raise SdkError(f"{MODULE}: scoped: operation_id must be non-empty")
        child = copy.copy(self)
        child._scope_operation_id = operation_id
        if node_id is not None:
            child._node_id = node_id
        return child

    def _observe_result(self, kind: ResultKind, value: Any, **fields: Any) -> None:
        for observer in self._runtime.result_observers:
            try:
                observation = ResultObservation(
                    kind,
                    self.run_id,
                    copy.deepcopy(value),
                    agent_id=self._agent_id,
                    node_id=self._node_id,
                    **fields,
                )
                observer.observe_result(observation)
            except Exception:
                logging.getLogger(__name__).warning(
                    f"{MODULE}: result observer failed", exc_info=True
                )

    @_active
    def annotate(self, name: str, value: str) -> None:
        held = self._annotations
        if held is None:
            raise SdkError(f"{MODULE}: annotate: is only available inside a @block")
        codes = isinstance(name, str) and isinstance(value, str)
        if not codes or not ANNOTATION_CODE.fullmatch(name) or not ANNOTATION_CODE.fullmatch(value):
            raise SdkError(f"{MODULE}: annotate: name and value must be short lowercase codes")
        if name in RESERVED_ANNOTATIONS:
            raise SdkError(f"{MODULE}: annotate: '{name}' is reserved")
        if name not in held and len(held) >= MAX_BLOCK_ANNOTATIONS:
            raise SdkError(f"{MODULE}: annotate: a block holds at most {MAX_BLOCK_ANNOTATIONS}")
        held[name] = value

    def _for_agent(self, agent_id: str, *, node_id: str | None = None) -> Self:
        child = copy.copy(self)
        child._agent_id = agent_id
        if node_id is not None:
            child._node_id = node_id
            child._agent_node_id = node_id
        return child

    def _enter_invocation(self, scope: InvocationScope | None = None) -> Self:
        child = copy.copy(self)
        isolated = self._runtime.policy_scope == "agent"
        child._nested = isolated and self._isolated
        child._isolated = isolated
        child._invocation = scope or InvocationScope(
            releases=ReleaseLedger(self._runtime.max_release_records)
        )
        child._receipts = list(self._receipts)
        return child

    def _within(self, calls: frozenset[Route] | None) -> Self:
        if calls is None:
            return self
        child = copy.copy(self)
        child._call_scopes = (*self._call_scopes, calls)
        return child

    def _collecting(self, annotations: dict[str, str]) -> Self:
        child = copy.copy(self)
        child._annotations = annotations
        return child

    def _share_call_scopes(self, caller: "Context") -> None:
        self._call_scopes = caller._call_scopes

    def _outside_call_scopes(self) -> Self:
        child = copy.copy(self)
        child._call_scopes = ()
        return child

    def _require_in_scope(self, operation: Operation) -> None:
        if any(operation.route not in scope for scope in self._call_scopes):
            raise MediationDenied(NODE_SCOPE_DENIAL)

    async def _refuse_out_of_scope(self, operation: Operation, effect_id: str) -> None:
        if all(operation.route in scope for scope in self._call_scopes):
            return

        async def refuse() -> EffectOutcome:
            raise MediationDenied(NODE_SCOPE_DENIAL)

        await self._audited_effect(operation, effect_id, refuse)

    async def _require_permission(self, permission: Permission) -> None:
        operation = self._operation(
            OperationKind.INVOKE, permission.resource, permission.action, snapshot_of(None)
        )
        denial = self._runtime.permission_denial(operation)
        if denial is None:
            return
        await self._audit(
            AuditEventType.OPERATION_DENIED,
            operation_id=operation.operation_id,
            parent_operation_id=operation.parent_operation_id,
            target=f"permission:{permission.resource}.{permission.action}",
            reason_code=denial,
        )
        raise MediationDenied(denial)

    def _at_node(self, node_id: str) -> Self:
        child = copy.copy(self)
        child._node_id = node_id
        return child

    def _trace_scope(self, unit_id: str | None = None) -> AbstractContextManager[None]:
        return self._runtime.audit.trace_scope(self.run_id, unit_id or self.run_id)

    async def _audit(self, event_type: AuditEventType, **fields: Any) -> None:
        if event_type is not AuditEventType.RUN_STARTED:
            await self._open_run()
        fields["attributes"] = {
            **(fields.get("attributes") or {}),
            RUN_IDENTITY_ATTRIBUTE: self._run.identity.trail_text,
        }
        await self._runtime.audit.aemit(
            event_type,
            self.run_id,
            agent_id=self._agent_id,
            principal_id=self._run.principal.requester.id,
            node_id=self._node_id,
            **fields,
        )

    async def _audit_failed(self, error: BaseException, **fields: Any) -> None:
        """Records BLOCK_FAILED; if that write fails, an effect error in flight is kept."""
        try:
            await self._audit(
                AuditEventType.BLOCK_FAILED, reason_code=failure_reason(error), **fields
            )
        except AuditWriteFailed as unrecorded:
            kept = effect_unaudited(error, unrecorded)
            if kept is None:
                raise
            raise kept from unrecorded

    async def _open_run(self, attributes: Mapping[str, str] | None = None) -> bool:
        run_audit = self._run.audit
        async with run_audit.opening:
            if run_audit.started:
                return False
            # Why: set only after RUN_STARTED is written, under the lock: concurrent branches
            # wait for it, and a failed write is tried again instead of skipped.
            await self._audit(AuditEventType.RUN_STARTED, attributes=attributes)
            run_audit.started = True
            return True

    async def _close_run(self, output: Any = None, *, failure: str | None = None) -> None:
        lifecycle = self._run.lifecycle
        if lifecycle.finished:
            return
        lifecycle.begin_closing()
        try:
            if failure is not None:
                await self._audit(AuditEventType.RUN_FAILED, reason_code=failure)
            else:
                await self._audit(AuditEventType.RUN_COMPLETED, decision=_run_decision(output))
        except AuditWriteFailed:
            lifecycle.end(recorded=False)
            self._runtime.end_run(self._run.identity.key, recorded=False)
            self._release_run_references()
            raise
        lifecycle.end(recorded=True)
        self._runtime.end_run(self._run.identity.key, recorded=True)
        self._release_run_references()

    def _release_run_references(self) -> None:
        self._receipts.clear()
        self._run.releases.last = None

    @property
    def _release_span(self) -> str:
        return "agent call" if self._isolated else "run"

    def _decided_in_run(self, result: ReleaseResult) -> bool:
        return self._run.releases.decided(result)

    def _decided_here(self, result: ReleaseResult) -> bool:
        """Released by the scope that decides for this context, or withheld by the run."""
        if result.decision is not ReleaseDecision.RELEASE or not self._isolated:
            return self._run.releases.decided(result)
        return self._invocation.releases.decided(result)

    def _released_in_call(self, digest: str) -> bool:
        return self._invocation.releases.has_released(digest)

    def _require_active(self) -> None:
        self._run.lifecycle.require_active()

    async def _finish(
        self,
        failure: str | None,
        closing_seconds: float,
        in_flight: BaseException | None = None,
    ) -> None:
        if await self._drain_to_end(closing_seconds, failure, in_flight):
            await self._end_run(self._run.releases.last, failure=failure, in_flight=in_flight)

    async def _drain_to_end(
        self, closing_seconds: float, failure: str | None, in_flight: BaseException | None
    ) -> bool:
        """Waits for the run's operations; False when the run had already ended."""
        lifecycle = self._run.lifecycle
        if lifecycle.finished:
            return False
        lifecycle.begin_closing()
        try:
            await lifecycle.drain(closing_seconds)
        except BaseException as error:
            await self._end_run(
                self._run.releases.last,
                failure=failure or failure_reason(error),
                in_flight=in_flight or error,
            )
            raise
        return True

    async def _end_run(
        self, output: Any, *, failure: str | None, in_flight: BaseException | None = None
    ) -> None:
        try:
            await _settled(asyncio.ensure_future(self._close_run(output, failure=failure)))
        except AuditWriteFailed as unrecorded:
            kept = effect_unaudited(in_flight, unrecorded)
            if kept is None:
                raise
            raise kept from unrecorded

    def _operation_audit(self, operation: Operation) -> OperationAudit:
        return OperationAudit(
            run_id=self.run_id,
            operation_id=operation.operation_id,
            parent_operation_id=operation.parent_operation_id,
            agent_id=self._agent_id,
            node_id=self._node_id,
            principal_id=self._run.principal.requester.id,
            run_identity=self._run.identity.trail_text,
        )

    async def _audit_operation(
        self,
        event_type: AuditEventType,
        operation: Operation,
        *,
        reason_code: str | None = None,
        attributes: Mapping[str, str] | None = None,
        replayed: bool = False,
    ) -> None:
        await self._audit(
            event_type,
            operation_id=operation.operation_id,
            parent_operation_id=operation.parent_operation_id,
            target=route_text(operation.route),
            reason_code=reason_code,
            attributes=attributes,
            replayed=replayed,
        )

    async def _audit_effect_outcome(
        self,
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
            await self._audit_operation(
                AuditEventType.OPERATION_COMPLETED,
                operation,
                attributes=attributes,
                replayed=replayed,
            )
            return
        reason = {EffectState.FAILED: EFFECT_FAILED, EffectState.UNKNOWN: UNKNOWN_OUTCOME}.get(
            outcome.state, outcome.state.value
        )
        await self._audit_operation(
            AuditEventType.OPERATION_FAILED,
            operation,
            reason_code=reason,
            attributes=attributes,
            replayed=replayed,
        )

    @leased
    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str | None = None
    ) -> EffectOutcome:
        """Without ``effect_id``, the registered tool of the route names the effect by its key."""
        if effect_id is None:
            effect_id = self._declared_effect_id(resource, action, value)
        effect_id = accepted_effect_id(MODULE, effect_id)
        payload = snapshot_of(value)
        operation = self._operation(OperationKind.TOOL_CALL, resource, action, payload)
        effects = self._runtime.effects

        async def dispatch() -> EffectOutcome:
            self._require_in_scope(operation)
            return await effects.run(operation, payload, effect_id=effect_id)

        return await self._audited_effect(operation, effect_id, dispatch)

    def _declared_effect_id(self, resource: str, action: str, value: Any) -> str:
        for registered in self._runtime.components.registered:
            if registered.route[1:] == (resource, action) and isinstance(value, dict):
                return tool_effect_id(self, registered, (), value, module=MODULE)
        raise SdkError(
            f"{MODULE}: call: {resource}.{action} is not a registered tool called with its "
            "arguments; pass effect_id="
        )

    @leased
    async def retry(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome:
        effect_id = _retried_effect_id(effect_id)
        payload = snapshot_of(value)
        operation = self._operation(OperationKind.TOOL_CALL, resource, action, payload)
        effects = self._runtime.effects

        async def redispatch() -> EffectOutcome:
            self._require_in_scope(operation)
            slot = await effects.latest_slot(self._journal_effect_id(effect_id))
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
                    f"{MODULE}: retry: effect '{effect_id}' in state "
                    f"{state.value} (certainty: {slot.certainty.value}) is not safe to retry: "
                    "a retry needs state failed, or state unknown with recovery "
                    "idempotent_key after its dispatch deadline, and the same route and "
                    "value; settle an unknown effect with runtime.resolve_effect",
                    effect_id=effect_id,
                    state=state,
                    certainty=slot.certainty.value,
                ) from refused

        return await self._audited_effect(operation, effect_id, redispatch, retried=True)

    async def tool[R](
        self,
        registered: "Registered[..., R]",
        *args: Any,
        effect_id: str | None = None,
        **kwargs: Any,
    ) -> R:
        return await registered.dispatch(self, args, kwargs, effect_id=effect_id)

    async def _audited_effect(
        self,
        operation: Operation,
        effect_id: str,
        dispatch: Callable[[], Awaitable[EffectOutcome]],
        *,
        retried: bool = False,
    ) -> EffectOutcome:
        await self._open_run()
        attributes = {"effect_id": effect_id}
        if retried:
            attributes[EFFECT_RETRY_ATTRIBUTE] = "true"
        self._run.effects_reached.add(effect_id)
        with self._runtime.audit.operation(self._operation_audit(operation)) as unit:
            try:
                outcome = await dispatch()
            except MediationDenied as denial:
                await self._audit_operation(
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
                    await self._audit_operation(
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
            await self._audit_effect_outcome(
                operation, outcome, effect_id, replayed=False, retried=retried
            )
        except AuditWriteFailed as unrecorded:
            raise EffectAuditWriteFailed(effect_id, outcome.state) from unrecorded
        if unit.unrecorded:
            raise EffectAuditWriteFailed(effect_id, outcome.state, "a transition was not recorded")
        return outcome

    def _journal_effect_id(self, effect_id: str) -> str:
        return effect_id

    @leased
    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any:
        if kind is OperationKind.TOOL_CALL:
            raise SdkError(
                f"{MODULE}: invoke: tool call '{resource}.{action}' is not journaled "
                "through invoke; use ctx.call with an effect_id"
            )
        payload = snapshot_of(value)
        operation = self._operation(kind, resource, action, payload)
        kernel = self._runtime.kernel
        await self._open_run()
        with self._runtime.audit.operation(self._operation_audit(operation)):
            try:
                self._require_in_scope(operation)
                permit = kernel.authorize(operation)
                content = await kernel.execute(permit.permit_id, payload)
            except MediationDenied as denial:
                await self._audit_operation(
                    AuditEventType.OPERATION_DENIED, operation, reason_code=denial.reason
                )
                raise
            except BaseException as error:
                await self._audit_operation(
                    AuditEventType.OPERATION_FAILED, operation, reason_code=failure_reason(error)
                )
                raise
        await self._audit_operation(AuditEventType.OPERATION_COMPLETED, operation)
        return exact_json(content)

    def _operation(
        self, kind: OperationKind, resource: str, action: str, payload: Snapshot
    ) -> Operation:
        return Operation(
            kind=kind,
            principal=self._run.principal,
            resource=resource,
            action=action,
            payload_digest=payload.digest,
            run_id=self._run.key,
            operation_id=new_id(),
            parent_operation_id=self._scope_operation_id,
        )

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._runtime.release_policy

    @leased
    async def verify(
        self,
        dimension_id: str,
        value: Any,
        evidence: Sequence[Any] = (),
        *,
        verifier_id: str | None = None,
    ) -> Verdict:
        receipts = await self._verify_receipts(dimension_id, value, evidence, verifier_id)
        return combine_verdicts([receipt.verdict for receipt in receipts])

    async def _verify_with_codes(
        self, dimension_id: str, value: Any
    ) -> tuple[Verdict, tuple[str, ...]]:
        receipts = await self._verify_receipts(dimension_id, value)
        codes = tuple(
            diagnostic.code
            for receipt in receipts
            for diagnostic in self._runtime.diagnostics_of(receipt)
        )
        return combine_verdicts([receipt.verdict for receipt in receipts]), codes

    async def _verify_receipts(
        self,
        dimension_id: str,
        value: Any,
        evidence: Sequence[Any] = (),
        verifier_id: str | None = None,
    ) -> tuple[Receipt, ...]:
        verifiers = self._runtime.verifiers_for(dimension_id)
        if not verifiers:
            raise SdkError(f"{MODULE}: verifier: none registered for '{dimension_id}'")
        if verifier_id is not None:
            verifiers = tuple(v for v in verifiers if v.verifier_id == verifier_id)
            if not verifiers:
                raise SdkError(
                    f"{MODULE}: verifier: '{verifier_id}' is not registered for '{dimension_id}'"
                )
        subject = snapshot_of(value)
        evidence_snapshots = [snapshot_of(item) for item in evidence]
        return await self._issue_receipts(verifiers, subject, evidence_snapshots)

    @leased
    async def _verify_dimensions(
        self, dimension_ids: Sequence[str], value: Any, evidence: Sequence[Any] = ()
    ) -> None:
        verifiers = [v for d in dimension_ids for v in self._runtime.verifiers_for(d)]
        if not verifiers:
            return
        subject = snapshot_of(value)
        evidence_snapshots = [snapshot_of(item) for item in evidence]
        await self._issue_receipts(verifiers, subject, evidence_snapshots)

    async def _issue_receipts(
        self, verifiers: Sequence[Verifier], subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> tuple[Receipt, ...]:
        async def issue(verifier: Verifier) -> Receipt:
            receipt = await self._issue_receipt(verifier, subject, evidence)
            self._remember_receipt(receipt)
            return receipt

        limit = self._runtime.max_parallel_verifications
        if len(verifiers) == 1 or limit == 1:
            return tuple([await issue(verifier) for verifier in verifiers])
        return tuple(await run_bounded([functools.partial(issue, v) for v in verifiers], limit))

    def _remember_receipt(self, receipt: Receipt) -> None:
        kept: list[Receipt] = []
        for held in self._receipts:
            if is_superseded(self._runtime, held, receipt):
                self._runtime.supersede_receipt(self._run.key, held, receipt)
            else:
                kept.append(held)
        self._receipts[:] = [*kept, receipt]
        self._supersede_stale(receipt)
        if self._isolated:
            self._invocation.issued.add(receipt)

    def _supersede_stale(self, receipt: Receipt) -> None:
        stale = self._invocation.stale
        for old in stale.about(receipt.subject_digest):
            if is_superseded(self._runtime, old, receipt):
                self._runtime.supersede_receipt(self._run.key, old, receipt)
                stale.discard(old)

    def _own_receipts(self, subject_digest: str) -> list[Receipt]:
        return [r for r in self._receipts if r.subject_digest == subject_digest]

    def _adopted_receipts(self, subject_digest: str) -> list[Receipt]:
        scope = self._invocation
        fresh: list[Receipt] = []
        for receipt in scope.adopted.about(subject_digest):
            if is_expired(self._runtime, receipt):
                scope.adopted.discard(receipt)
                scope.stale.add(receipt)
            else:
                fresh.append(receipt)
        return fresh

    async def parallel(self, *calls: Any, limit: int | None = None) -> list[Any]:
        return await run_parallel(calls, limit=limit)

    @leased
    async def delegate(
        self, agent: Callable[..., Awaitable[Any]], /, *args: Any, **kwargs: Any
    ) -> Any:
        return await delegate_run(self, agent, args, kwargs)

    async def model(self, name: str, value: Any) -> Any:
        return await self.invoke(OperationKind.MODEL_CALL, name, MODEL_ACTION, value)

    @leased
    async def release(self, value: Any, evidence: Sequence[Any] = ()) -> ReleaseResult:
        subject = snapshot_of(value)
        evidence_snapshots = tuple(snapshot_of(item) for item in evidence)
        self._run.releases.require_room("run")
        self._invocation.releases.require_room("agent call")
        self._invocation.last_subject = subject.digest
        try:
            judgement = await self._judge_release(subject, evidence_snapshots)
            judged = judgement.result
            unenforced = not self._runtime.release_enforced and is_shortfall(judged)
            policy = judgement.basis.policy
            required = () if policy is None else sorted(policy.referenced_dimensions)
            attributes = {"required_dimensions": ",".join(required)}
            if unenforced:
                attributes[ENFORCED_ATTRIBUTE] = "false"
            if self._run.entry is not None:
                attributes[ENTRY_ATTRIBUTE] = self._run.entry
            await self._audit(
                AuditEventType.RELEASE_DECIDED,
                parent_operation_id=self._scope_operation_id,
                target=RELEASE_TARGET,
                decision=judged.decision,
                reason_code=judged.reason,
                attributes=attributes,
                policy_version=judgement.policy_version,
            )
        except AuditWriteFailed:
            return self._decided(ReleaseResult(ReleaseDecision.BLOCK, None, AUDIT_UNAVAILABLE))
        self._observe_result(
            ResultKind.RELEASE,
            value,
            parent_operation_id=self._scope_operation_id,
            decision=judged.decision,
            reason_code=judged.reason,
            diagnostic_codes=tuple(d.code for d in judged.diagnostics),
        )
        result = released_unenforced(judged, subject) if unenforced else judged
        if result.decision is ReleaseDecision.RELEASE:
            self._invocation.releases.record_released(subject.digest)
            self._run.releases.record_released(subject.digest)
        return self._decided(result)

    def _decided(self, result: ReleaseResult) -> ReleaseResult:
        if result.decision is not ReleaseDecision.RELEASE:
            result = self._run.releases.record_withheld(result)
        self._invocation.releases.last = result
        if not self._nested:
            self._run.releases.last = result
        return result

    async def _judge_release(
        self, subject: Snapshot, evidence: Sequence[Snapshot] = ()
    ) -> ReleaseJudgement:
        version, basis = self._runtime.release_state(agent_node_id=self._agent_node_id)
        disclosure_denial = self._runtime.release_disclosure_denial(self._run.key, subject.digest)
        if disclosure_denial is not None:
            blocked = ReleaseResult(ReleaseDecision.BLOCK, None, disclosure_denial)
            return ReleaseJudgement(blocked, basis, version)
        for _ in range(MAX_RELEASE_EVALUATIONS):
            policy = basis.policy
            if policy is None or basis.denial is not None:
                return ReleaseJudgement(blocked_by(basis), basis, version)
            if self._runtime.receipts_in_use:
                await self._issue_missing_receipts(subject, policy, evidence)
            judged = (version, basis)
            version, basis = self._runtime.release_state(agent_node_id=self._agent_node_id)
            if (version, basis) == judged:
                gated = self._gate_release(subject, policy, declared_context(evidence))
                return ReleaseJudgement(gated, basis, version)
        if basis.policy is None or basis.denial is not None:
            return ReleaseJudgement(blocked_by(basis), basis, version)
        changed = ReleaseResult(ReleaseDecision.BLOCK, None, POLICY_CHANGED)
        return ReleaseJudgement(changed, basis, version)

    def _gate_release(
        self, subject: Snapshot, policy: ReleasePolicy, context: str | None
    ) -> ReleaseResult:
        if not self._runtime.receipts_in_use:
            return self._runtime.gate.release(subject, (), policy, context_digest=context)
        members = [
            *self._own_receipts(subject.digest),
            *self._adopted_receipts(subject.digest),
        ]
        try:
            sealed = self._runtime.seal_receipts(self._run.key, subject.digest, members)
        except ReceiptSetRefused as refusal:
            reason = UNAUTHENTICATED_REASON_PREFIX + refusal.reason
            return ReleaseResult(ReleaseDecision.ABSTAIN, None, reason)
        return self._runtime.gate.release_sealed(
            subject, sealed, policy, run_id=self._run.key, context_digest=context
        )

    async def _issue_missing_receipts(
        self, subject: Snapshot, policy: ReleasePolicy, evidence: Sequence[Snapshot] = ()
    ) -> None:
        own = self._own_receipts(subject.digest)
        adopted = self._adopted_receipts(subject.digest)
        missing = uncovered_verifiers(self._runtime, policy, evidence, own, adopted=adopted)
        if missing:
            await self._issue_receipts(missing, subject, evidence)

    async def _issue_receipt(
        self, verifier: Verifier, subject: Snapshot, evidence: Sequence[Snapshot]
    ) -> Receipt:
        await self._open_run()
        calls = _MediatedVerificationCalls(self)
        async with self._runtime.verification_slots.held():
            receipt = await self._runtime.issue_receipt(
                verifier, calls, subject, evidence, run_id=self._run.key
            )
        diagnostic_codes = ",".join(d.code for d in self._runtime.diagnostics_of(receipt))
        await self._audit(
            AuditEventType.VERIFICATION_COMPLETED,
            operation_id=calls.operation_id,
            parent_operation_id=calls.parent_operation_id,
            target=verifier.dimension_id,
            decision=receipt.verdict,
            attributes={
                "verifier_id": verifier.verifier_id,
                "verifier_version": verifier.verifier_version,
                "receipt_id": receipt.tag,
                "diagnostic_codes": diagnostic_codes,
            },
        )
        return receipt

    @_active
    def read(self, label: SecurityLabel) -> None:
        self._runtime.require_labels()
        self._runtime.tracker.observe(self._run.key, label)

    @_active
    def label(self, value: Any, label: SecurityLabel) -> SignedLabel:
        return self._runtime.issue_label(self._run.key, snapshot_of(value), label)

    @_active
    def read_signed(self, value: Any, signed: SignedLabel) -> None:
        self._runtime.require_labels()
        label = self._runtime.labels.admit(signed, self._run.key, snapshot_of(value).digest)
        self._runtime.tracker.observe(self._run.key, label)

    @_active
    def declassify(self, declassifier_id: str, value: Any) -> Any:
        self._runtime.require_labels()
        input_label = self._runtime.tracker.current(self._run.key)
        declassifier = self._runtime.labels.declassifier_for(declassifier_id, input_label)
        if declassifier.transform is None:
            raise LabelError(f"{MODULE}: declassifier: '{declassifier_id}' has no transform")
        output = declassifier.transform(value)
        self._runtime.issue_declassification(
            self._run.key, declassifier_id, input_label, snapshot_of(output)
        )
        return output


class _MediatedVerificationCalls:
    def __init__(self, context: Context) -> None:
        self._operation_id = new_id()
        self._parent_operation_id = context.scope_operation_id
        self._verification = context.scoped(self._operation_id)._outside_call_scopes()

    @property
    def principal(self) -> PrincipalContext:
        return self._verification.principal

    @property
    def operation_id(self) -> str:
        return self._operation_id

    @property
    def parent_operation_id(self) -> str | None:
        return self._parent_operation_id

    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        return await self._verification.invoke(OperationKind.MODEL_CALL, resource, action, value)

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        return await self._verification.invoke(OperationKind.INVOKE, resource, action, value)


__all__ = [
    "Context",
    "ENTRY_ATTRIBUTE",
    "EffectAuditWriteFailed",
    "effect_unaudited",
    "leased",
]
