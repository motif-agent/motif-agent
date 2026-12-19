from dataclasses import replace
from typing import Any

import pytest

from tystio.agent.app import Permission
from tystio.agent.kernel.operation import OperationKind
from tystio.agent.kernel.policy.view import BundlePhase
from tystio.agent.kernel.signing import HmacVerifier
from tystio.agent.sdk.security.assembly import ProtectionFacts
from tystio.agent.sdk.security.config import (
    Protection,
    ProtectionStatus,
    SecurityPosture,
    SigningPath,
)
from tystio.agent.sdk.security.report import build_security_report
from tystio.agent.sdk.security.validation import DurableStateFacts, InformationFlowDeclaration

ACTIVE = ProtectionStatus.ACTIVE
DISABLED = ProtectionStatus.DISABLED
NOT_DECLARED = ProtectionStatus.NOT_DECLARED
KEY = b"k" * 32


class PublicKeyVerifier:
    symmetric = False

    def verify(self, payload: bytes, signature: str) -> bool:
        return False


def signing(name: str, **changes: Any) -> SigningPath:
    path = SigningPath(
        name=name,
        key=None,
        signer=None,
        verifier=PublicKeyVerifier(),
        allow_symmetric=False,
        development_key=b"d" * 32,
    )
    return replace(path, **changes)


UNLABELED_ROUTE = (OperationKind.TOOL_CALL, "db", "read")
UNANCHORED = DurableStateFacts("policy", None, anchored=False, version_floor=False)

SECURE = ProtectionFacts(
    posture=SecurityPosture.SECURE,
    policy_phase=BundlePhase.FRESH,
    policy_label="policy-1",
    pending_revocations=frozenset(),
    bundle_attached=True,
    allowed_delegations_declared=True,
    delegation_proofs_declared=True,
    allow_unsigned_delegation_chains=False,
    approval_enforced=True,
    environment_enforced=True,
    receipts_in_use=True,
    require_sealed=True,
    policy_requires_assurance=True,
    labels_in_use=True,
    journal_in_use=True,
    volatile_journal=False,
    receipt_signing=signing("receipt"),
    label_signing=signing("label"),
    information_flow=InformationFlowDeclaration(True, ()),
    durable_state=(DurableStateFacts("policy", None, anchored=True, version_floor=False),),
    replay_guard_durable=True,
    audit_recording=True,
    audit_write_failures=False,
    audit_fail_closed=True,
    release_enforced=True,
    directory_isolates_tenants=True,
    granted_permissions=frozenset({Permission("mail", "send")}),
    audit_principals_fingerprinted=True,
    released_returns_checked=True,
)


def test_a_fully_declared_secure_runtime_reports_every_protection_active() -> None:
    report = build_security_report(SECURE)
    assert report.disabled == frozenset()
    assert report.active == frozenset(Protection) - {Protection.RECEIPT_KEY_SECRECY}
    assert "no symmetric receipt key" in report.state_of(Protection.RECEIPT_KEY_SECRECY).detail
    assert not report.weakened
    assert not report.execution_denied
    assert "tenant isolation enforced" in report.state_of(Protection.PERMISSION_POLICY).detail
    assert "1 routes" in report.state_of(Protection.PERMISSION_POLICY).detail
    assert "keyed fingerprints" in report.state_of(Protection.AUDIT).detail


CASES: list[tuple[dict[str, Any], Protection, ProtectionStatus, str]] = [
    ({"bundle_attached": False}, Protection.POLICY_BUNDLE, DISABLED, "without a policy bundle"),
    ({"bundle_attached": False}, Protection.EXECUTION_GUARD, DISABLED, "without a policy"),
    ({"policy_phase": BundlePhase.EXPIRED}, Protection.POLICY_BUNDLE, ACTIVE, "denies every"),
    (
        {"directory_isolates_tenants": False, "granted_permissions": None},
        Protection.PERMISSION_POLICY,
        ACTIVE,
        "tenant isolation is not enforced",
    ),
    (
        {"allowed_delegations_declared": False},
        Protection.DELEGATION_CONTROL,
        ACTIVE,
        "checked against signed proofs",
    ),
    (
        {"allowed_delegations_declared": False, "delegation_proofs_declared": False},
        Protection.DELEGATION_CONTROL,
        ACTIVE,
        "delegation chains are rejected",
    ),
    (
        {"delegation_proofs_declared": False, "allow_unsigned_delegation_chains": True},
        Protection.SIGNED_DELEGATION,
        DISABLED,
        "self-asserted chains",
    ),
    (
        {"delegation_proofs_declared": False},
        Protection.SIGNED_DELEGATION,
        NOT_DECLARED,
        "no requirement",
    ),
    ({"receipts_in_use": False}, Protection.SEALED_RELEASE, NOT_DECLARED, "not in use"),
    ({"require_sealed": False}, Protection.SEALED_RELEASE, DISABLED, "allow_unsealed_release"),
    ({"approval_enforced": False}, Protection.APPROVAL, NOT_DECLARED, "no requirement"),
    (
        {"environment_enforced": False},
        Protection.ENVIRONMENT_EVIDENCE,
        NOT_DECLARED,
        "no requirement",
    ),
    ({"journal_in_use": False}, Protection.DURABLE_EFFECT_JOURNAL, NOT_DECLARED, "closed"),
    ({"volatile_journal": True}, Protection.DURABLE_EFFECT_JOURNAL, DISABLED, "in-memory"),
    ({"receipts_in_use": False}, Protection.RECEIPT_KEY_SECRECY, NOT_DECLARED, "not in use"),
    (
        {"receipt_signing": signing("receipt", verifier=None, key=KEY)},
        Protection.RECEIPT_KEY_SECRECY,
        ACTIVE,
        "supplied by the caller",
    ),
    (
        {"receipt_signing": signing("receipt", verifier=None)},
        Protection.RECEIPT_KEY_SECRECY,
        DISABLED,
        "public in the source code",
    ),
    (
        {"receipt_signing": signing("receipt", verifier=HmacVerifier(KEY))},
        Protection.RECEIPT_ASYMMETRIC,
        DISABLED,
        "verifier is symmetric",
    ),
    (
        {"receipt_signing": signing("receipt", verifier=None)},
        Protection.RECEIPT_ASYMMETRIC,
        DISABLED,
        "development receipt key is public",
    ),
    (
        {"receipt_signing": signing("receipt", verifier=None, key=KEY)},
        Protection.RECEIPT_ASYMMETRIC,
        DISABLED,
        "allow_symmetric_receipts",
    ),
    (
        {"receipts_in_use": False},
        Protection.RECEIPT_ASYMMETRIC,
        DISABLED,
        "releases that need assurance are withheld",
    ),
    (
        {"receipts_in_use": False, "policy_requires_assurance": False},
        Protection.RECEIPT_ASYMMETRIC,
        NOT_DECLARED,
        "not in use",
    ),
    (
        {"delegation_proofs_declared": False},
        Protection.REPLAY_GUARD_DURABLE,
        NOT_DECLARED,
        "no requirement",
    ),
    (
        {"replay_guard_durable": False},
        Protection.REPLAY_GUARD_DURABLE,
        DISABLED,
        "forgotten on restart",
    ),
    ({"durable_state": ()}, Protection.STATE_ROLLBACK_FLOOR, NOT_DECLARED, "no durable state"),
    (
        {"durable_state": (UNANCHORED,)},
        Protection.STATE_ROLLBACK_FLOOR,
        DISABLED,
        "no minimum version or tail anchor for: policy",
    ),
    ({"labels_in_use": False}, Protection.LABEL_ASYMMETRIC, NOT_DECLARED, "labels are not"),
    (
        {"label_signing": signing("label", verifier=HmacVerifier(KEY))},
        Protection.LABEL_ASYMMETRIC,
        DISABLED,
        "label verifier is symmetric",
    ),
    (
        {"information_flow": InformationFlowDeclaration(False, ())},
        Protection.INFORMATION_FLOW,
        NOT_DECLARED,
        "not controlled",
    ),
    (
        {"information_flow": InformationFlowDeclaration(True, (UNLABELED_ROUTE,))},
        Protection.INFORMATION_FLOW,
        DISABLED,
        "unlabeled source routes",
    ),
    ({"audit_recording": False}, Protection.AUDIT, NOT_DECLARED, "no audit sink"),
    (
        {"audit_principals_fingerprinted": False},
        Protection.AUDIT,
        ACTIVE,
        "recorded as given",
    ),
    ({"audit_write_failures": True}, Protection.AUDIT, ACTIVE, "refused or raised"),
    (
        {"audit_write_failures": True, "audit_fail_closed": False},
        Protection.AUDIT,
        DISABLED,
        "continued without the record",
    ),
    (
        {"release_enforced": False},
        Protection.RELEASE_ENFORCEMENT,
        DISABLED,
        "allow_unenforced_release",
    ),
    (
        {"released_returns_checked": False},
        Protection.RELEASED_RETURNS,
        DISABLED,
        "require_released_returns is off",
    ),
]


@pytest.mark.parametrize(
    ("changes", "protection", "status", "detail"),
    CASES,
    ids=[f"{case[1]}-{case[2]}-{index}" for index, case in enumerate(CASES)],
)
def test_each_weakened_or_undeclared_fact_names_its_protection(
    changes: dict[str, Any], protection: Protection, status: ProtectionStatus, detail: str
) -> None:
    report = build_security_report(replace(SECURE, **changes))
    state = report.state_of(protection)
    assert state.status is status
    assert detail in state.detail
    assert report.weakened is bool(report.disabled)
    assert report.weakened or status is not DISABLED


@pytest.mark.parametrize("phase", [BundlePhase.NONE, BundlePhase.EXPIRED, BundlePhase.REVOKED])
def test_a_denying_bundle_phase_denies_execution(phase: BundlePhase) -> None:
    assert build_security_report(replace(SECURE, policy_phase=phase)).execution_denied
