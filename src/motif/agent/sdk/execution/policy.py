from collections.abc import Mapping, Sequence

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    Receipt,
    SealedReceiptSet,
    VerificationCalls,
    Verifier,
)
from motif.agent.core.assurance.release import ReleasePolicy
from motif.agent.core.digest import Snapshot
from motif.agent.core.mediation.kernel import Operation, Route
from motif.agent.core.mediation.labels import (
    DeclassificationGrant,
    DisclosureRule,
    LabelError,
    LabelTracker,
    SecurityLabel,
    SignedLabel,
)
from motif.agent.sdk.agents.policy_scope import AgentPolicyScope
from motif.agent.sdk.audit.emitter import AuditEmitter
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.release.verification import RELEASE_TARGET
from motif.agent.sdk.security.config import (
    ReleaseBasis,
    SecurityAssembly,
    SecurityPosture,
    SecurityReport,
    unavailable_release_policy,
)
from motif.agent.sdk.security.report import build_security_report
from motif.agent.sdk.security.signing import LabelIssuer, ReceiptIssuer

MODULE = "sdk/execution/policy.py"


class RuntimePolicy:
    """The release policy, receipts and labels of a runtime, as its runs reach them."""

    def __init__(
        self,
        *,
        security: SecurityAssembly,
        audit: AuditEmitter,
        issuer: ReceiptIssuer,
        tracker: LabelTracker,
        label_issuer: LabelIssuer,
        source_labels: Mapping[Route, SecurityLabel],
        disclosure: DisclosureRule | None,
        agent_scope: AgentPolicyScope | None,
    ) -> None:
        self._security = security
        self.audit = audit
        self._receipt_issuer = issuer
        self.tracker = tracker
        self._label_issuer = label_issuer
        self._source_labels = dict(source_labels)
        self._disclosure = disclosure
        self._agent_scope = agent_scope

    @property
    def posture(self) -> SecurityPosture:
        return self._security.posture

    @property
    def policy_version(self) -> str:
        return self.audit.policy_version

    def diagnostics_of(self, receipt: Receipt) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.diagnostics.get(receipt, ())

    def recall_diagnostics(self, receipt_id: str) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.recall_diagnostics(receipt_id)

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._security.release_basis().policy or unavailable_release_policy()

    def release_basis(self) -> ReleaseBasis:
        return self._security.release_basis()

    def release_state(self, agent_node_id: str | None = None) -> tuple[str, ReleaseBasis]:
        basis = self._security.release_basis()
        if self._agent_scope is not None and agent_node_id is not None:
            basis = self._agent_scope.basis_for(agent_node_id)
        return self.policy_version, basis

    def permission_denial(self, operation: Operation) -> str | None:
        return self._security.permission_denial(operation)

    def security_report(self) -> SecurityReport:
        return build_security_report(self._security.protection_facts())

    async def issue_receipt(
        self,
        verifier: Verifier,
        calls: VerificationCalls,
        subject: Snapshot,
        evidence: Sequence[Snapshot] = (),
        run_id: str | None = None,
    ) -> Receipt:
        self.require_receipts()
        return await self._receipt_issuer.issue(verifier, calls, subject, evidence, run_id)

    def seal_receipts(
        self, run_id: str, subject_digest: str, receipts: Sequence[Receipt]
    ) -> SealedReceiptSet:
        self.require_receipts()
        return self._receipt_issuer.seal(run_id, subject_digest, receipts)

    def supersede_receipt(self, run_id: str, held: Receipt, newer: Receipt) -> None:
        self.require_receipts()
        self._receipt_issuer.supersede(run_id, held, newer)

    @property
    def receipts_in_use(self) -> bool:
        return self._security.receipts_in_use

    @property
    def release_enforced(self) -> bool:
        return self._security.release_enforced

    def require_receipts(self) -> None:
        if not self.receipts_in_use:
            raise SdkError(
                f"{MODULE}: receipts: not in use; register a verifier and configure receipt "
                "keys to issue receipts"
            )

    def observe_replayed_source(self, route: Route, run_id: str) -> None:
        label = self._source_labels.get(route)
        if label is not None:
            self.tracker.observe(run_id, label)

    def release_disclosure_denial(self, run_id: str, payload_digest: str) -> str | None:
        if self._disclosure is None:
            return None
        return self._disclosure.release_denial(run_id, payload_digest, RELEASE_TARGET)

    @property
    def labels_in_use(self) -> bool:
        return self._security.labels_in_use

    def require_labels(self) -> None:
        if not self.labels_in_use:
            raise LabelError(
                f"{MODULE}: labels: not in use; declare destinations, declassifiers or "
                "source_labels to enable labels"
            )

    def issue_label(self, run_id: str, value: Snapshot, label: SecurityLabel) -> SignedLabel:
        self.require_labels()
        return self._label_issuer.label(run_id, value, label)

    def issue_declassification(
        self, run_id: str, declassifier_id: str, input_label: SecurityLabel, output: Snapshot
    ) -> DeclassificationGrant:
        self.require_labels()
        return self._label_issuer.declassify(run_id, declassifier_id, input_label, output)


__all__ = ["RuntimePolicy"]
