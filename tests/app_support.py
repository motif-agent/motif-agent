import itertools
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from motif.agent._internal.runtime.clock import wall_clock
from motif.agent._internal.runtime.policy.holder import PolicyHolder
from motif.agent.app import SigningKeys
from motif.agent.ext.storage.journal import FileEffectJournal
from motif.agent.ext.trust.asymmetric import Ed25519Signer, Ed25519Verifier, generate_private_key
from motif.agent.ext.trust.authoring import seal
from motif.agent.kernel.audit import AuditEvent
from motif.agent.kernel.permission import StaticDirectory
from motif.agent.kernel.permission_value import Permission
from motif.agent.kernel.policy.bundle import PolicyBundle, RiskTier
from motif.agent.kernel.policy.layers import PolicyLayer
from motif.agent.kernel.principal import PrincipalContext, PrincipalRef
from motif.agent.kernel.signing import HmacVerifier
from motif.agent.sdk import MODEL_ACTION, SecurityConfig
from motif.agent.sdk.security.signing import HmacSigner

BUNDLE_KEY = b"b" * 32
JOURNALS = itertools.count()
EventKey = tuple[str, str, str, str]


class Recorded:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)

    def sequence(self) -> list[EventKey]:
        return [
            (str(e.event_type), e.target or "", str(e.decision or ""), e.reason_code or "")
            for e in self.events
        ]


def signing_keys() -> SigningKeys:
    private = generate_private_key()
    return SigningKeys(
        receipt_signer=Ed25519Signer("receipt-1", private),
        receipt_verifier=Ed25519Verifier("receipt-1", private.public_key()),
    )


def policy_holder(required: frozenset[str]) -> PolicyHolder:
    now = datetime.now(UTC)
    holder = PolicyHolder(HmacVerifier(BUNDLE_KEY), wall_clock)
    holder.offer(
        seal(
            HmacSigner(BUNDLE_KEY),
            PolicyBundle(
                bundle_id="central",
                version=1,
                issued_at=now,
                soft_expires_at=now + timedelta(hours=1),
                hard_expires_at=now + timedelta(hours=4),
                layers=(PolicyLayer("org", required_dimensions=required),),
                default_risk=RiskTier.LOW,
            ),
        )
    )
    return holder


TEST_PRINCIPAL = PrincipalContext(
    requester=PrincipalRef("user", "test-user"),
    actor=PrincipalRef("agent", "test-agent"),
    service=PrincipalRef("service", "test-service"),
    tenant_id="test-tenant",
)


def open_directory(*permissions: Permission) -> StaticDirectory:
    held = frozenset(permissions)
    principal = TEST_PRINCIPAL
    refs: list[PrincipalRef] = [principal.requester, principal.actor, principal.service]
    return StaticDirectory({ref: held for ref in refs})


def secure_kwargs(
    tmp_path: Path,
    *,
    required: frozenset[str] = frozenset(),
    permissions: tuple[Permission, ...] = (),
    sink: Recorded | None = None,
) -> dict[str, Any]:
    return {
        "policy": policy_holder(required),
        "principals": open_directory(*permissions),
        "keys": signing_keys(),
        "audit": sink or Recorded(),
        "journal": FileEffectJournal(tmp_path / f"journal-{next(JOURNALS)}.log"),
        "security_options": {},
    }


def security_for(kwargs: Mapping[str, Any]) -> SecurityConfig:
    keys: SigningKeys = kwargs["keys"]
    return SecurityConfig(
        policy_holder=kwargs["policy"],
        principal_directory=kwargs["principals"],
        **keys.security_fields(),
    )


MODEL_PERMISSION = Permission("chat-model", MODEL_ACTION)
