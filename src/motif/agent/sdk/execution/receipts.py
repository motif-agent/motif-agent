import functools
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from motif.agent.core.assurance.receipt import Receipt, ReceiptSetRefused, Verifier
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
from motif.agent.sdk.execution.parallel import run_bounded
from motif.agent.sdk.release.verification import (
    MAX_RELEASE_EVALUATIONS,
    POLICY_CHANGED,
    ReleaseJudgement,
    blocked_by,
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
    verifiers = ctx._runtime._verifiers_for(dimension_id)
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
    runtime = ctx._runtime
    verifiers = [v for d in dimension_ids for v in runtime._verifiers_for(d)]
    if not verifiers:
        return
    subject = snapshot_of(value)
    evidence_snapshots = [snapshot_of(item) for item in evidence]
    await issue_receipts(ctx, verifiers, subject, evidence_snapshots)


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

    limit = ctx._runtime._max_parallel_verifications
    if len(verifiers) == 1 or limit == 1:
        return tuple([await issue(verifier) for verifier in verifiers])
    return tuple(await run_bounded([functools.partial(issue, v) for v in verifiers], limit))


def _remember_receipt(ctx: "Context", receipt: Receipt) -> None:
    runtime = ctx._runtime
    run_key = ctx._run.key
    held = ctx._receipts
    kept: list[Receipt] = []
    for earlier in held:
        if is_superseded(runtime, earlier, receipt):
            runtime._supersede_receipt(run_key, earlier, receipt)
        else:
            kept.append(earlier)
    held[:] = [*kept, receipt]
    _supersede_stale(ctx, receipt)
    if ctx._isolated:
        ctx._invocation.issued.add(receipt)


def _supersede_stale(ctx: "Context", receipt: Receipt) -> None:
    runtime = ctx._runtime
    stale = ctx._invocation.stale
    for old in stale.about(receipt.subject_digest):
        if is_superseded(runtime, old, receipt):
            runtime._supersede_receipt(ctx._run.key, old, receipt)
            stale.discard(old)


def _own_receipts(ctx: "Context", subject_digest: str) -> list[Receipt]:
    return [r for r in ctx._receipts if r.subject_digest == subject_digest]


def _adopted_receipts(ctx: "Context", subject_digest: str) -> list[Receipt]:
    runtime = ctx._runtime
    scope = ctx._invocation
    fresh: list[Receipt] = []
    for receipt in scope.adopted.about(subject_digest):
        if is_expired(runtime, receipt):
            scope.adopted.discard(receipt)
            scope.stale.add(receipt)
        else:
            fresh.append(receipt)
    return fresh


async def judge_release(
    ctx: "Context", subject: Snapshot, evidence: Sequence[Snapshot] = ()
) -> ReleaseJudgement:
    """Judge ``subject`` against the policy in force, issuing the receipts it still lacks."""
    runtime = ctx._runtime
    run_key = ctx._run.key
    agent_node_id = ctx._agent_node_id
    version, basis = runtime._release_state(agent_node_id=agent_node_id)
    disclosure_denial = runtime._release_disclosure_denial(run_key, subject.digest)
    if disclosure_denial is not None:
        blocked = ReleaseResult(ReleaseDecision.BLOCK, None, disclosure_denial)
        return ReleaseJudgement(blocked, basis, version)
    for _ in range(MAX_RELEASE_EVALUATIONS):
        policy = basis.policy
        if policy is None or basis.denial is not None:
            return ReleaseJudgement(blocked_by(basis), basis, version)
        if runtime._receipts_in_use:
            await _issue_missing_receipts(ctx, subject, policy, evidence)
        judged = (version, basis)
        version, basis = runtime._release_state(agent_node_id=agent_node_id)
        if (version, basis) == judged:
            gated = _gate_release(ctx, subject, policy, declared_context(evidence))
            return ReleaseJudgement(gated, basis, version)
    if basis.policy is None or basis.denial is not None:
        return ReleaseJudgement(blocked_by(basis), basis, version)
    changed = ReleaseResult(ReleaseDecision.BLOCK, None, POLICY_CHANGED)
    return ReleaseJudgement(changed, basis, version)


def _gate_release(
    ctx: "Context", subject: Snapshot, policy: ReleasePolicy, context: str | None
) -> ReleaseResult:
    runtime = ctx._runtime
    if not runtime._receipts_in_use:
        return runtime._gate.release(subject, (), policy, context_digest=context)
    run_key = ctx._run.key
    members = [
        *_own_receipts(ctx, subject.digest),
        *_adopted_receipts(ctx, subject.digest),
    ]
    try:
        sealed = runtime._seal_receipts(run_key, subject.digest, members)
    except ReceiptSetRefused as refusal:
        reason = UNAUTHENTICATED_REASON_PREFIX + refusal.reason
        return ReleaseResult(ReleaseDecision.ABSTAIN, None, reason)
    return runtime._gate.release_sealed(
        subject, sealed, policy, run_id=run_key, context_digest=context
    )


async def _issue_missing_receipts(
    ctx: "Context", subject: Snapshot, policy: ReleasePolicy, evidence: Sequence[Snapshot] = ()
) -> None:
    own = _own_receipts(ctx, subject.digest)
    adopted = _adopted_receipts(ctx, subject.digest)
    missing = uncovered_verifiers(ctx._runtime, policy, evidence, own, adopted=adopted)
    if missing:
        await issue_receipts(ctx, missing, subject, evidence)


async def _issue_receipt(
    ctx: "Context", verifier: Verifier, subject: Snapshot, evidence: Sequence[Snapshot]
) -> Receipt:
    runtime = ctx._runtime
    await ctx._open_run()
    calls = MediatedVerificationCalls(ctx)
    async with runtime._verification_slots.held():
        receipt = await runtime._issue_receipt(
            verifier, calls, subject, evidence, run_id=ctx._run.key
        )
    diagnostic_codes = ",".join(d.code for d in runtime._diagnostics_of(receipt))
    await ctx._audit(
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
    "MediatedVerificationCalls",
    "issue_receipts",
    "judge_release",
    "verify_dimensions",
    "verify_receipts",
]
