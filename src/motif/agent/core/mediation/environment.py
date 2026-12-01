from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType

from motif.agent.core.mediation.kernel import Operation, Route
from motif.agent.core.runs.clock import Clock
from motif.agent.core.signing import SignatureVerifier, canonical_bytes, signature_holds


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


def profile_requirements(
    profile: EnvironmentProfile, routes: Iterable[Route]
) -> dict[Route, frozenset[Capability]]:
    required = capabilities_of(profile)
    return {route: required for route in routes}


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
            return "no_environment_evidence"
        verifier = self._trusted_issuers.get(evidence.issuer_id)
        if verifier is None:
            return "untrusted_issuer"
        if not signature_holds(verifier, evidence_payload(evidence), evidence.tag):
            return "evidence_forged"
        if self._clock() >= evidence.expires_at:
            return "evidence_expired"
        if evidence.environment_id != environment_id:
            return "environment_mismatch"
        missing = sorted(str(item) for item in required - evidence.capabilities)
        if missing:
            return f"missing_capability:{missing[0]}"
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
