import functools
from collections.abc import Collection, Sequence
from typing import Any

from motif.agent.core.assurance.receipt import (
    Receipt,
    ReceiptSetRefused,
    ReceiptState,
    Verdict,
    Verifier,
    context_digest_of,
)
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
from motif.agent.sdk.audit.emitter import AUDIT_UNAVAILABLE, AuditWriteFailed
from motif.agent.sdk.audit.observation import ResultKind
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.effect_calls import invoke_operation
from motif.agent.sdk.execution.frame import Frame
from motif.agent.sdk.execution.parallel import run_bounded
from motif.agent.sdk.execution.scopes import AGENT_CALL_SPAN, ENTRY_ATTRIBUTE, RUN_SPAN
from motif.agent.sdk.release.verification import (
    MAX_RELEASE_EVALUATIONS,
    POLICY_CHANGED,
    RELEASE_TARGET,
    ReleaseJudgement,
    blocked_by,
    combine_verdicts,
    declared_context,
    identity_of,
    is_shortfall,
    released_unenforced,
)

MODULE = "sdk/execution/receipts.py"

ENFORCED_ATTRIBUTE = "enforced"


def is_expired(frame: Frame, receipt: Receipt) -> bool:
    return frame.services.clock() >= receipt.expires_at


def _is_superseded(frame: Frame, held: Receipt, newer: Receipt) -> bool:
    if held.tag == newer.tag:
        return False
    if held.subject_digest != newer.subject_digest:
        return False
    if held.verifier_identity != newer.verifier_identity:
        return False
    return (
        held.verdict is Verdict.UNKNOWN
        or is_expired(frame, held)
        or frame.services.authority.standing_of(held) is ReceiptState.POLICY_MISMATCH
    )


def _uncovered_verifiers(
    frame: Frame,
    policy: ReleasePolicy,
    evidence: Sequence[Snapshot],
    own: Collection[Receipt],
    *,
    adopted: Collection[Receipt],
) -> list[Verifier]:
    context = context_digest_of(evidence)
    declared = declared_context(evidence)
    services = frame.services
    authority = services.authority

    def bound(receipt: Receipt) -> bool:
        return receipt.context_digest == context or authority.ignores_evidence(receipt)

    covered = {
        receipt.verifier_identity
        for receipt in own
        if (declared is None or bound(receipt))
        and authority.standing_of(receipt) is not ReceiptState.POLICY_MISMATCH
    }
    covered.update(receipt.verifier_identity for receipt in adopted if bound(receipt))
    return [
        verifier
        for dimension_id in sorted(policy.referenced_dimensions)
        for verifier in services.verifiers_for(dimension_id)
        if identity_of(verifier) not in covered
    ]


async def verify_receipts(
    frame: Frame,
    dimension_id: str,
    value: Any,
    evidence: Sequence[Any] = (),
    *,
    verifier_id: str | None = None,
) -> tuple[Receipt, ...]:
    """Issue and keep a receipt from each verifier of ``dimension_id`` for ``value``."""
    verifiers = frame.services.verifiers_for(dimension_id)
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
    return await _issue_receipts(frame, verifiers, subject, evidence_snapshots)


async def verify_dimensions(
    frame: Frame, dimension_ids: Sequence[str], value: Any, evidence: Sequence[Any] = ()
) -> None:
    """Issue and keep a receipt from every verifier of each dimension, if any is registered."""
    services = frame.services
    verifiers = [v for d in dimension_ids for v in services.verifiers_for(d)]
    if not verifiers:
        return
    subject = snapshot_of(value)
    evidence_snapshots = [snapshot_of(item) for item in evidence]
    await _issue_receipts(frame, verifiers, subject, evidence_snapshots)


async def verify_with_codes(
    frame: Frame, dimension_id: str, value: Any
) -> tuple[Verdict, tuple[str, ...]]:
    receipts = await verify_receipts(frame, dimension_id, value)
    services = frame.services
    codes = tuple(
        diagnostic.code for receipt in receipts for diagnostic in services.diagnostics_of(receipt)
    )
    return combine_verdicts([receipt.verdict for receipt in receipts]), codes


async def _issue_receipts(
    frame: Frame,
    verifiers: Sequence[Verifier],
    subject: Snapshot,
    evidence: Sequence[Snapshot],
) -> tuple[Receipt, ...]:
    """Run the verifiers, at most the runtime's parallel limit at once, and keep each receipt."""

    async def issue(verifier: Verifier) -> Receipt:
        receipt = await _issue_receipt(frame, verifier, subject, evidence)
        _remember_receipt(frame, receipt)
        return receipt

    limit = frame.services.max_parallel_verifications
    if len(verifiers) == 1 or limit == 1:
        return tuple([await issue(verifier) for verifier in verifiers])
    return tuple(await run_bounded([functools.partial(issue, v) for v in verifiers], limit))


def _remember_receipt(frame: Frame, receipt: Receipt) -> None:
    services = frame.services
    held = frame.receipts
    kept: list[Receipt] = []
    for earlier in held:
        if _is_superseded(frame, earlier, receipt):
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
        if _is_superseded(frame, old, receipt):
            services.supersede_receipt(frame.run.key, old, receipt)
            stale.discard(old)


def _own_receipts(frame: Frame, subject_digest: str) -> list[Receipt]:
    return [r for r in frame.receipts if r.subject_digest == subject_digest]


def _adopted_receipts(frame: Frame, subject_digest: str) -> list[Receipt]:
    scope = frame.invocation
    fresh: list[Receipt] = []
    for receipt in scope.adopted.about(subject_digest):
        if is_expired(frame, receipt):
            scope.adopted.discard(receipt)
            scope.stale.add(receipt)
        else:
            fresh.append(receipt)
    return fresh


async def judge_release(
    frame: Frame, subject: Snapshot, evidence: Sequence[Snapshot] = ()
) -> ReleaseJudgement:
    """Judge ``subject`` against the policy in force, issuing the receipts it still lacks."""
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
            await _issue_missing_receipts(frame, subject, policy, evidence)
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
    frame: Frame, subject: Snapshot, policy: ReleasePolicy, evidence: Sequence[Snapshot] = ()
) -> None:
    own = _own_receipts(frame, subject.digest)
    adopted = _adopted_receipts(frame, subject.digest)
    missing = _uncovered_verifiers(frame, policy, evidence, own, adopted=adopted)
    if missing:
        await _issue_receipts(frame, missing, subject, evidence)


async def _issue_receipt(
    frame: Frame, verifier: Verifier, subject: Snapshot, evidence: Sequence[Snapshot]
) -> Receipt:
    services = frame.services
    await frame.open_run()
    calls = MediatedVerificationCalls(frame)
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
    """The calls a verifier makes, each mediated under its own operation id."""

    def __init__(self, frame: Frame) -> None:
        self._operation_id = new_id()
        self._parent_operation_id = frame.scope_operation_id
        self._verification = frame.scoped(self._operation_id).outside_call_scopes()

    @property
    def principal(self) -> PrincipalContext:
        return self._verification.run.principal

    @property
    def operation_id(self) -> str:
        return self._operation_id

    @property
    def parent_operation_id(self) -> str | None:
        return self._parent_operation_id

    async def invoke(self, resource: str, action: str, value: Any) -> Any:
        return await self._mediated(OperationKind.MODEL_CALL, resource, action, value)

    async def lookup(self, resource: str, action: str, value: Any) -> Any:
        return await self._mediated(OperationKind.INVOKE, resource, action, value)

    async def _mediated(self, kind: OperationKind, resource: str, action: str, value: Any) -> Any:
        verification = self._verification
        with verification.lease():
            return await invoke_operation(verification, kind, resource, action, value=value)


async def decide_release(frame: Frame, value: Any, evidence: Sequence[Any] = ()) -> ReleaseResult:
    """Judge, record and observe one release; the run and the agent call keep the result."""
    subject = snapshot_of(value)
    evidence_snapshots = tuple(snapshot_of(item) for item in evidence)
    frame.run.releases.require_room(RUN_SPAN)
    frame.invocation.releases.require_room(AGENT_CALL_SPAN)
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
        return _kept(frame, ReleaseResult(ReleaseDecision.BLOCK, None, AUDIT_UNAVAILABLE))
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
    return _kept(frame, result)


def _kept(frame: Frame, result: ReleaseResult) -> ReleaseResult:
    if result.decision is not ReleaseDecision.RELEASE:
        result = frame.run.releases.record_withheld(result)
    frame.invocation.releases.last = result
    if not frame.nested:
        frame.run.releases.last = result
    return result


__all__ = [
    "MediatedVerificationCalls",
    "decide_release",
    "is_expired",
    "judge_release",
    "verify_dimensions",
    "verify_receipts",
    "verify_with_codes",
]
