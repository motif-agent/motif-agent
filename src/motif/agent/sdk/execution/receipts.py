import functools
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from motif.agent.core.assurance.receipt import Receipt, ReceiptSetRefused, Verdict, Verifier
from motif.agent.core.assurance.release import (
    UNAUTHENTICATED_REASON_PREFIX,
    ReleaseDecision,
    ReleasePolicy,
    ReleaseResult,
)
from motif.agent.core.audit import AuditEventType
from motif.agent.core.digest import Snapshot, snapshot_of
from motif.agent.core.mediation.kernel import OperationKind
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.runs.ids import new_id
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.frame import Frame, derived, frame_of
from motif.agent.sdk.execution.parallel import run_bounded
from motif.agent.sdk.release.verification import (
    MAX_RELEASE_EVALUATIONS,
    POLICY_CHANGED,
    ReleaseJudgement,
    blocked_by,
    combine_verdicts,
    declared_context,
    is_expired,
    is_superseded,
    uncovered_verifiers,
)

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context

MODULE = "sdk/execution/receipts.py"


async def verify_receipts(
    ctx: "Context",
    dimension_id: str,
    value: Any,
    evidence: Sequence[Any] = (),
    *,
    verifier_id: str | None = None,
) -> tuple[Receipt, ...]:
    """Issue and keep a receipt from each verifier of ``dimension_id`` for ``value``."""
    verifiers = frame_of(ctx).services.verifiers_for(dimension_id)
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
    return await issue_receipts(ctx, verifiers, subject, evidence_snapshots)


async def verify_dimensions(
    ctx: "Context", dimension_ids: Sequence[str], value: Any, evidence: Sequence[Any] = ()
) -> None:
    """Issue and keep a receipt from every verifier of each dimension, if any is registered."""
    services = frame_of(ctx).services
    verifiers = [v for d in dimension_ids for v in services.verifiers_for(d)]
    if not verifiers:
        return
    subject = snapshot_of(value)
    evidence_snapshots = [snapshot_of(item) for item in evidence]
    await issue_receipts(ctx, verifiers, subject, evidence_snapshots)


async def verify_with_codes(
    ctx: "Context", dimension_id: str, value: Any
) -> tuple[Verdict, tuple[str, ...]]:
    receipts = await verify_receipts(ctx, dimension_id, value)
    services = frame_of(ctx).services
    codes = tuple(
        diagnostic.code for receipt in receipts for diagnostic in services.diagnostics_of(receipt)
    )
    return combine_verdicts([receipt.verdict for receipt in receipts]), codes


async def issue_receipts(
    ctx: "Context",
    verifiers: Sequence[Verifier],
    subject: Snapshot,
    evidence: Sequence[Snapshot],
) -> tuple[Receipt, ...]:
    """Run the verifiers, at most the runtime's parallel limit at once, and keep each receipt."""

    async def issue(verifier: Verifier) -> Receipt:
        receipt = await _issue_receipt(ctx, verifier, subject, evidence)
        _remember_receipt(ctx, receipt)
        return receipt

    limit = frame_of(ctx).services.max_parallel_verifications
    if len(verifiers) == 1 or limit == 1:
        return tuple([await issue(verifier) for verifier in verifiers])
    return tuple(await run_bounded([functools.partial(issue, v) for v in verifiers], limit))


def _remember_receipt(ctx: "Context", receipt: Receipt) -> None:
    frame = frame_of(ctx)
    services = frame.services
    held = frame.receipts
    kept: list[Receipt] = []
    for earlier in held:
        if is_superseded(services, earlier, receipt):
            services.supersede_receipt(frame.run.key, earlier, receipt)
        else:
            kept.append(earlier)
    held[:] = [*kept, receipt]
    _supersede_stale(frame, receipt)
    if frame.isolated:
        frame.invocation.issued.add(receipt)


def _supersede_stale(frame: Frame, receipt: Receipt) -> None:
    services = frame.services
    stale = frame.invocation.stale
    for old in stale.about(receipt.subject_digest):
        if is_superseded(services, old, receipt):
            services.supersede_receipt(frame.run.key, old, receipt)
            stale.discard(old)


def _own_receipts(frame: Frame, subject_digest: str) -> list[Receipt]:
    return [r for r in frame.receipts if r.subject_digest == subject_digest]


def _adopted_receipts(frame: Frame, subject_digest: str) -> list[Receipt]:
    scope = frame.invocation
    fresh: list[Receipt] = []
    for receipt in scope.adopted.about(subject_digest):
        if is_expired(frame.services, receipt):
            scope.adopted.discard(receipt)
            scope.stale.add(receipt)
        else:
            fresh.append(receipt)
    return fresh


async def judge_release(
    ctx: "Context", subject: Snapshot, evidence: Sequence[Snapshot] = ()
) -> ReleaseJudgement:
    """Judge ``subject`` against the policy in force, issuing the receipts it still lacks."""
    frame = frame_of(ctx)
    services = frame.services
    agent_node_id = frame.agent_node_id
    version, basis = services.release_state(agent_node_id=agent_node_id)
    disclosure_denial = services.release_disclosure_denial(frame.run.key, subject.digest)
    if disclosure_denial is not None:
        blocked = ReleaseResult(ReleaseDecision.BLOCK, None, disclosure_denial)
        return ReleaseJudgement(blocked, basis, version)
    for _ in range(MAX_RELEASE_EVALUATIONS):
        policy = basis.policy
        if policy is None or basis.denial is not None:
            return ReleaseJudgement(blocked_by(basis), basis, version)
        if services.receipts_in_use:
            await _issue_missing_receipts(ctx, subject, policy, evidence)
        judged = (version, basis)
        version, basis = services.release_state(agent_node_id=agent_node_id)
        if (version, basis) == judged:
            gated = _gate_release(frame, subject, policy, declared_context(evidence))
            return ReleaseJudgement(gated, basis, version)
    if basis.policy is None or basis.denial is not None:
        return ReleaseJudgement(blocked_by(basis), basis, version)
    changed = ReleaseResult(ReleaseDecision.BLOCK, None, POLICY_CHANGED)
    return ReleaseJudgement(changed, basis, version)


def _gate_release(
    frame: Frame, subject: Snapshot, policy: ReleasePolicy, context: str | None
) -> ReleaseResult:
    services = frame.services
    if not services.receipts_in_use:
        return services.gate.release(subject, (), policy, context_digest=context)
    run_key = frame.run.key
    members = [
        *_own_receipts(frame, subject.digest),
        *_adopted_receipts(frame, subject.digest),
    ]
    try:
        sealed = services.seal_receipts(run_key, subject.digest, members)
    except ReceiptSetRefused as refusal:
        reason = UNAUTHENTICATED_REASON_PREFIX + refusal.reason
        return ReleaseResult(ReleaseDecision.ABSTAIN, None, reason)
    return services.gate.release_sealed(
        subject, sealed, policy, run_id=run_key, context_digest=context
    )


async def _issue_missing_receipts(
    ctx: "Context", subject: Snapshot, policy: ReleasePolicy, evidence: Sequence[Snapshot] = ()
) -> None:
    frame = frame_of(ctx)
    own = _own_receipts(frame, subject.digest)
    adopted = _adopted_receipts(frame, subject.digest)
    missing = uncovered_verifiers(frame.services, policy, evidence, own, adopted=adopted)
    if missing:
        await issue_receipts(ctx, missing, subject, evidence)


async def _issue_receipt(
    ctx: "Context", verifier: Verifier, subject: Snapshot, evidence: Sequence[Snapshot]
) -> Receipt:
    frame = frame_of(ctx)
    services = frame.services
    await frame.open_run()
    calls = MediatedVerificationCalls(ctx)
    async with services.verification_slots.held():
        receipt = await services.issue_receipt(
            verifier, calls, subject, evidence, run_id=frame.run.key
        )
    diagnostic_codes = ",".join(d.code for d in services.diagnostics_of(receipt))
    await frame.audit(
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


class MediatedVerificationCalls:
    def __init__(self, context: "Context") -> None:
        """The calls a verifier makes, each mediated under its own operation id."""
        self._operation_id = new_id()
        self._parent_operation_id = context.scope_operation_id
        scoped = context.scoped(self._operation_id)
        self._verification = derived(scoped, frame_of(scoped).outside_call_scopes())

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
    "MediatedVerificationCalls",
    "issue_receipts",
    "judge_release",
    "verify_dimensions",
    "verify_receipts",
    "verify_with_codes",
]
