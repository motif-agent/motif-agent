from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType

from motif.agent.core.digest import canonical_bytes
from motif.agent.core.mediation.kernel import Operation, Route
from motif.agent.core.mediation.reasons import RefusalReason
from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import SignatureVerifier, payload_signature_holds


class Capability(StrEnum):
    PROCESS_ISOLATION = "process_isolation"
    CREDENTIAL_ISOLATION = "credential_isolation"
    NETWORK_MEDIATION = "network_mediation"
    FILESYSTEM_RESTRICTION = "filesystem_restriction"
    TRUSTED_RECEIPT_ISSUER = "trusted_receipt_issuer"
    CONTROLLED_RELEASE = "controlled_release"


class EnvironmentProfile(StrEnum):
    TIER0_DEVELOPMENT = "tier0_development"
    TIER1_MANAGED = "tier1_managed"
    TIER2_ISOLATED = "tier2_isolated"


PROFILE_CAPABILITIES: Mapping[EnvironmentProfile, frozenset[Capability]] = MappingProxyType(
    {
        EnvironmentProfile.TIER0_DEVELOPMENT: frozenset(),
        EnvironmentProfile.TIER1_MANAGED: frozenset(
            {Capability.NETWORK_MEDIATION, Capability.CREDENTIAL_ISOLATION}
        ),
        EnvironmentProfile.TIER2_ISOLATED: frozenset(Capability),
    }
)


def capabilities_of(profile: EnvironmentProfile) -> frozenset[Capability]:
    return PROFILE_CAPABILITIES[profile]


@dataclass(frozen=True)
class EnvironmentEvidence:
    environment_id: str
    capabilities: frozenset[Capability]
    issuer_id: str
    issued_at: datetime
    expires_at: datetime
    tag: str


def evidence_payload(evidence: EnvironmentEvidence) -> bytes:
    fields = {
        "environment_id": evidence.environment_id,
        "capabilities": sorted(str(item) for item in evidence.capabilities),
        "issuer_id": evidence.issuer_id,
        "issued_at": evidence.issued_at.isoformat(),
        "expires_at": evidence.expires_at.isoformat(),
    }
    return canonical_bytes(fields)


class EnvironmentVerifier:
    def __init__(self, trusted_issuers: Mapping[str, SignatureVerifier], clock: Clock) -> None:
        self._trusted_issuers = dict(trusted_issuers)
        self._clock = clock

    def check(
        self,
        evidence: EnvironmentEvidence | None,
        environment_id: str,
        required: frozenset[Capability],
    ) -> str | None:
        if evidence is None:
            return RefusalReason.NO_ENVIRONMENT_EVIDENCE
        verifier = self._trusted_issuers.get(evidence.issuer_id)
        if verifier is None:
            return RefusalReason.UNTRUSTED_ISSUER
        if not payload_signature_holds(verifier, lambda: evidence_payload(evidence), evidence.tag):
            return RefusalReason.EVIDENCE_FORGED
        now = self._clock()
        if now < evidence.issued_at:
            return RefusalReason.EVIDENCE_NOT_YET_VALID
        if now >= evidence.expires_at:
            return RefusalReason.EVIDENCE_EXPIRED
        if evidence.environment_id != environment_id:
            return RefusalReason.ENVIRONMENT_MISMATCH
        missing = sorted(str(item) for item in required - evidence.capabilities)
        if missing:
            return f"{RefusalReason.MISSING_CAPABILITY}:{missing[0]}"
        return None


class EnvironmentRule:
    def __init__(
        self,
        verifier: EnvironmentVerifier,
        evidence_source: Callable[[], EnvironmentEvidence | None],
        environment_id: str,
        requirements: Mapping[Route, frozenset[Capability]],
    ) -> None:
        self._verifier = verifier
        self._evidence_source = evidence_source
        self._environment_id = environment_id
        self._requirements = dict(requirements)

    def __call__(self, operation: Operation) -> str | None:
        required = self._requirements.get(operation.route)
        if not required:
            return None
        return self._verifier.check(self._evidence_source(), self._environment_id, required)


__all__ = [
    "Capability",
    "EnvironmentEvidence",
    "EnvironmentProfile",
    "EnvironmentRule",
    "EnvironmentVerifier",
    "capabilities_of",
    "evidence_payload",
]
