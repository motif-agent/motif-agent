import functools
import re
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from typing import TYPE_CHECKING, Any, Concatenate, Self

from motif.agent.core.assurance.receipt import Verdict
from motif.agent.core.assurance.release import ReleaseDecision, ReleasePolicy, ReleaseResult
from motif.agent.core.audit import AuditEventType
from motif.agent.core.checks import require_nonempty_text
from motif.agent.core.digest import snapshot_of
from motif.agent.core.effects.ids import EffectIds
from motif.agent.core.effects.outcome import EffectOutcome
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.mediation.labels import LabelError, SecurityLabel, SignedLabel
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.runs.run_identity import RunIdentity
from motif.agent.sdk.agents.delegation import delegate_run
from motif.agent.sdk.audit.emitter import AUDIT_UNAVAILABLE, AuditWriteFailed
from motif.agent.sdk.audit.observation import ResultKind
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution import effect_calls
from motif.agent.sdk.execution.adapters import MODEL_ACTION
from motif.agent.sdk.execution.frame import Frame, derived
from motif.agent.sdk.execution.parallel import run_parallel
from motif.agent.sdk.execution.receipts import judge_release, verify_receipts
from motif.agent.sdk.execution.scopes import InvocationScope, RunScope
from motif.agent.sdk.release.verification import (
    RELEASE_TARGET,
    combine_verdicts,
    is_shortfall,
    released_unenforced,
)

MODULE = "sdk/execution/context.py"

if TYPE_CHECKING:
    from motif.agent.sdk.agents.registered import Registered
    from motif.agent.sdk.execution.runtime import Runtime
    from motif.agent.sdk.execution.services import RuntimeServices


ENFORCED_ATTRIBUTE = "enforced"
ENTRY_ATTRIBUTE = "entry"
ANNOTATION_CODE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
MAX_BLOCK_ANNOTATIONS = 8
RESERVED_ANNOTATIONS = frozenset({"role"})


def open_context(
    services: "RuntimeServices", identity: RunIdentity, principal: PrincipalContext
) -> "Context":
    context = Context.__new__(Context)
    context._frame = _frame_for(services, identity, principal)
    return context


def leased[C: Context, **P, R](
    method: Callable[Concatenate[C, P], Coroutine[Any, Any, R]],
) -> Callable[Concatenate[C, P], Coroutine[Any, Any, R]]:
    async def guarded(self: C, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._frame.lease():
            return await method(self, *args, **kwargs)

    functools.update_wrapper(guarded, method)
    return guarded


def _active[**P, R](
    method: Callable[Concatenate["Context", P], R],
) -> Callable[Concatenate["Context", P], R]:
    def guarded(self: "Context", /, *args: P.args, **kwargs: P.kwargs) -> R:
        self._frame.require_active()
        return method(self, *args, **kwargs)

    functools.update_wrapper(guarded, method)
    return guarded


def _frame_for(
    services: "RuntimeServices", identity: RunIdentity, principal: PrincipalContext
) -> Frame:
    return Frame(
        services,
        RunScope(identity, principal, max_release_records=services.max_release_records),
        InvocationScope.opened(services.max_release_records),
    )


class Context:
    def __init__(
        self, runtime: "Runtime", identity: RunIdentity, principal: PrincipalContext
    ) -> None:
        self._frame = _frame_for(runtime._services, identity, principal)

    @property
    def effects_reached(self) -> frozenset[str]:
        return frozenset(self._frame.run.effects_reached)

    @property
    def run_id(self) -> str:
        return self._frame.run_id

    @property
    def last_release(self) -> ReleaseResult | None:
        frame = self._frame
        if frame.isolated:
            return frame.invocation.releases.last
        return frame.run.releases.last

    def effect_ids(self, label: str) -> EffectIds:
        """The effect id sequence of ``label`` in this run; every context of the run shares it."""
        return self._frame.effect_ids(label)

    @property
    def principal(self) -> PrincipalContext:
        return self._frame.run.principal

    @property
    def scope_operation_id(self) -> str | None:
        return self._frame.scope_operation_id

    @property
    def node_id(self) -> str | None:
        return self._frame.node_id

    @property
    def agent_id(self) -> str | None:
        return self._frame.agent_id

    def scoped(self, operation_id: str, *, node_id: str | None = None) -> Self:
        require_nonempty_text(MODULE, "scoped: operation_id", operation_id, error=SdkError)
        return derived(self, self._frame.scoped(operation_id, node_id=node_id))

    @_active
    def annotate(self, name: str, value: str) -> None:
        held = self._frame.annotations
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

    @leased
    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str | None = None
    ) -> EffectOutcome:
        """Without ``effect_id``, the registered tool of the route names the effect by its key."""
        frame = self._frame
        value, effect_id = effect_calls.call_request(
            frame, resource, action, value, effect_id=effect_id
        )
        return await effect_calls.call_requested(
            frame, resource, action, value, effect_id=effect_id
        )

    @leased
    async def retry(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome:
        return await effect_calls.retry_call(
            self._frame, resource, action, value, effect_id=effect_id
        )

    async def tool[R](
        self,
        registered: "Registered[..., R]",
        *args: Any,
        effect_id: str | None = None,
        **kwargs: Any,
    ) -> R:
        return await registered.dispatch(self, args, kwargs, effect_id=effect_id)

    @leased
    async def invoke(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any:
        return await effect_calls.invoke_operation(self._frame, kind, resource, action, value=value)

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._frame.services.release_policy

    @leased
    async def verify(
        self,
        dimension_id: str,
        value: Any,
        evidence: Sequence[Any] = (),
        *,
        verifier_id: str | None = None,
    ) -> Verdict:
        receipts = await verify_receipts(
            self._frame, dimension_id, value, evidence, verifier_id=verifier_id
        )
        return combine_verdicts([receipt.verdict for receipt in receipts])

    async def parallel(self, *calls: Any, limit: int | None = None) -> list[Any]:
        return await run_parallel(calls, limit=limit)

    @leased
    async def delegate(
        self, agent: Callable[..., Awaitable[Any]], /, *args: Any, **kwargs: Any
    ) -> Any:
        return await delegate_run(self._frame, agent, args, kwargs)

    async def model(self, name: str, value: Any) -> Any:
        return await self.invoke(OperationKind.MODEL_CALL, name, MODEL_ACTION, value)

    @leased
    async def release(self, value: Any, evidence: Sequence[Any] = ()) -> ReleaseResult:
        frame = self._frame
        subject = snapshot_of(value)
        evidence_snapshots = tuple(snapshot_of(item) for item in evidence)
        frame.run.releases.require_room("run")
        frame.invocation.releases.require_room("agent call")
        frame.invocation.last_subject = subject.digest
        try:
            judgement = await judge_release(frame, subject, evidence_snapshots)
            judged = judgement.result
            unenforced = not frame.services.release_enforced and is_shortfall(judged)
            policy = judgement.basis.policy
            required = () if policy is None else sorted(policy.referenced_dimensions)
            attributes = {"required_dimensions": ",".join(required)}
            if unenforced:
                attributes[ENFORCED_ATTRIBUTE] = "false"
            if frame.run.entry is not None:
                attributes[ENTRY_ATTRIBUTE] = frame.run.entry
            await frame.audit(
                AuditEventType.RELEASE_DECIDED,
                parent_operation_id=frame.scope_operation_id,
                target=RELEASE_TARGET,
                decision=judged.decision,
                reason_code=judged.reason,
                attributes=attributes,
                policy_version=judgement.policy_version,
            )
        except AuditWriteFailed:
            return self._decided(ReleaseResult(ReleaseDecision.BLOCK, None, AUDIT_UNAVAILABLE))
        frame.observe_result(
            ResultKind.RELEASE,
            value,
            parent_operation_id=frame.scope_operation_id,
            decision=judged.decision,
            reason_code=judged.reason,
            diagnostic_codes=tuple(d.code for d in judged.diagnostics),
        )
        result = released_unenforced(judged, subject) if unenforced else judged
        if result.decision is ReleaseDecision.RELEASE:
            frame.invocation.releases.record_released(subject.digest)
            frame.run.releases.record_released(subject.digest)
        return self._decided(result)

    def _decided(self, result: ReleaseResult) -> ReleaseResult:
        frame = self._frame
        if result.decision is not ReleaseDecision.RELEASE:
            result = frame.run.releases.record_withheld(result)
        frame.invocation.releases.last = result
        if not frame.nested:
            frame.run.releases.last = result
        return result

    @_active
    def read(self, label: SecurityLabel) -> None:
        services, run_key = self._frame.services, self._frame.run.key
        services.require_labels()
        services.tracker.observe(run_key, label)

    @_active
    def label(self, value: Any, label: SecurityLabel) -> SignedLabel:
        return self._frame.services.issue_label(self._frame.run.key, snapshot_of(value), label)

    @_active
    def read_signed(self, value: Any, signed: SignedLabel) -> None:
        services, run_key = self._frame.services, self._frame.run.key
        services.require_labels()
        label = services.labels.admit(signed, run_key, snapshot_of(value).digest)
        services.tracker.observe(run_key, label)

    @_active
    def declassify(self, declassifier_id: str, value: Any) -> Any:
        services, run_key = self._frame.services, self._frame.run.key
        services.require_labels()
        input_label = services.tracker.current(run_key)
        declassifier = services.labels.declassifier_for(declassifier_id, input_label)
        if declassifier.transform is None:
            raise LabelError(f"{MODULE}: declassifier: '{declassifier_id}' has no transform")
        output = declassifier.transform(value)
        services.issue_declassification(run_key, declassifier_id, input_label, snapshot_of(output))
        return output


__all__ = [
    "Context",
    "ENTRY_ATTRIBUTE",
    "leased",
    "open_context",
]
