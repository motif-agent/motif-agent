import threading
from collections.abc import Mapping

from tystio.agent._internal.runtime.runs.run_identity import OpenRuns, RunNotOpen
from tystio.agent.kernel.labels import (
    DeclassificationGrant,
    Declassifier,
    Destination,
    LabelError,
    SecurityLabel,
    SignedLabel,
    declassification_payload,
    label_payload,
)
from tystio.agent.kernel.operation import Operation, OperationKind
from tystio.agent.kernel.reasons import RefusalReason
from tystio.agent.kernel.signing import SignatureVerifier, payload_signature_holds, signature_holds

MODULE = "_internal/runtime/labels.py"


def _new_grants() -> dict[str, "DeclassificationGrant"]:
    return {}


TRACKER_OWNER = "label_tracker"


GRANTS_OWNER = "declassification_grants"


class LabelTracker:
    def __init__(self, *, open_runs: OpenRuns) -> None:
        self._open_runs = open_runs
        self._lock = threading.Lock()

    def observe(self, run_id: str, label: SecurityLabel) -> None:
        with self._lock:
            scope = self._open_runs.scope(run_id)
            held: SecurityLabel = scope.peek(TRACKER_OWNER) or SecurityLabel()
            scope.put(TRACKER_OWNER, held.join(label))

    def current(self, run_id: str) -> SecurityLabel:
        with self._lock:
            scope = self._open_runs.peek(run_id)
            held = None if scope is None else scope.peek(TRACKER_OWNER)
            return SecurityLabel() if held is None else held


class LabelAuthority:
    def __init__(
        self,
        issuer_id: str,
        verifier: SignatureVerifier,
        declassifiers: Mapping[str, Declassifier],
        *,
        open_runs: OpenRuns,
    ) -> None:
        self._issuer_id = issuer_id
        self._verifier = verifier
        self._declassifiers = dict(declassifiers)
        self._open_runs = open_runs

    def admit(self, signed: SignedLabel, run_id: str, snapshot_digest: str) -> SecurityLabel:
        if signed.run_id != run_id:
            raise LabelError(f"{MODULE}: label: signed for a different run")
        if signed.snapshot_digest != snapshot_digest:
            raise LabelError(f"{MODULE}: label: signed for a different value")
        if signed.issuer_id != self._issuer_id:
            raise LabelError(f"{MODULE}: label: issuer is not this authority")
        if not payload_signature_holds(self._verifier, lambda: label_payload(signed), signed.tag):
            raise LabelError(f"{MODULE}: label: tag does not verify")
        return signed.label

    def declassifier_for(self, declassifier_id: str, input_label: SecurityLabel) -> Declassifier:
        declassifier = self._declassifiers.get(declassifier_id)
        if declassifier is None:
            raise LabelError(f"{MODULE}: declassifier: '{declassifier_id}' is not registered")
        if not declassifier.max_input.dominates(input_label):
            raise LabelError(
                f"{MODULE}: declassifier: input label exceeds the limit of '{declassifier_id}'"
            )
        return declassifier

    def accept_declassification(self, grant: DeclassificationGrant) -> None:
        if grant.issuer_id != self._issuer_id:
            raise LabelError(f"{MODULE}: declassification: issuer is not this authority")
        if not payload_signature_holds(
            self._verifier, lambda: declassification_payload(grant), grant.tag
        ):
            raise LabelError(f"{MODULE}: declassification: tag does not verify")
        declassifier = self.declassifier_for(grant.declassifier_id, grant.input_label)
        if declassifier.output != grant.output_label:
            raise LabelError(
                f"{MODULE}: declassification: output is not the output of '{grant.declassifier_id}'"
            )
        try:
            scope = self._open_runs.scope(grant.run_id)
        except RunNotOpen as error:
            raise LabelError(f"{MODULE}: declassification: run is not open") from error
        scope.state(GRANTS_OWNER, _new_grants)[grant.snapshot_digest] = grant

    def approved_for(self, run_id: str, snapshot_digest: str) -> DeclassificationGrant | None:
        scope = self._open_runs.peek(run_id)
        grants: dict[str, DeclassificationGrant] | None = (
            None if scope is None else scope.peek(GRANTS_OWNER)
        )
        grant = None if grants is None else grants.get(snapshot_digest)
        if grant is None:
            return None
        if grant.issuer_id != self._issuer_id:
            return None
        if not signature_holds(self._verifier, declassification_payload(grant), grant.tag):
            return None
        return grant


class DisclosureRule:
    def __init__(
        self,
        tracker: LabelTracker,
        authority: LabelAuthority,
        destinations: Mapping[str, Destination],
        kinds: frozenset[OperationKind],
        *,
        public_when_undeclared: frozenset[OperationKind] = frozenset(),
    ) -> None:
        self._tracker = tracker
        self._authority = authority
        self._destinations = dict(destinations)
        self._kinds = kinds
        self._public_when_undeclared = public_when_undeclared

    def __call__(self, operation: Operation) -> str | None:
        if operation.kind not in self._kinds:
            if operation.kind not in self._public_when_undeclared:
                return None
            destination = self._public_unless_declared(operation.resource)
            return self._clearance_denial(destination, self._tracker.current(operation.run_id))
        if operation.kind is OperationKind.RELEASE:
            return self.release_denial(
                operation.run_id, operation.payload_digest, operation.resource
            )
        declared = self._destinations.get(operation.resource)
        if declared is None:
            return RefusalReason.UNKNOWN_DESTINATION
        return self._clearance_denial(declared, self._tracker.current(operation.run_id))

    def release_denial(self, run_id: str, payload_digest: str, destination_id: str) -> str | None:
        declared = self._destinations.get(destination_id)
        if declared is None:
            return RefusalReason.UNKNOWN_DESTINATION
        return self._clearance_denial(declared, self._released_label(run_id, payload_digest))

    def _released_label(self, run_id: str, payload_digest: str) -> SecurityLabel:
        effective = self._tracker.current(run_id)
        approved = self._authority.approved_for(run_id, payload_digest)
        if approved is not None and approved.input_label.dominates(effective):
            return approved.output_label
        return effective

    def _public_unless_declared(self, destination_id: str) -> Destination:
        return self._destinations.get(destination_id, Destination(destination_id, SecurityLabel()))

    @staticmethod
    def _clearance_denial(destination: Destination, effective: SecurityLabel) -> str | None:
        if not destination.clearance.dominates(effective):
            return RefusalReason.LABEL_EXCEEDS_DESTINATION_CLEARANCE
        return None


__all__ = ["DisclosureRule", "LabelAuthority", "LabelTracker"]
