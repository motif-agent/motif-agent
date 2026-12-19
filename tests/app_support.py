import itertools
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from tystio.agent._internal.runtime.policy.holder import PolicyHolder
from tystio.agent.app import SigningKeys
from tystio.agent.ext.storage.journal import FileEffectJournal
from tystio.agent.ext.trust.asymmetric import Ed25519Signer, Ed25519Verifier, generate_private_key
from tystio.agent.ext.trust.authoring import seal
from tystio.agent.kernel.audit import AuditEvent
from tystio.agent.kernel.permission import StaticDirectory
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.kernel.policy.bundle import PolicyBundle, RiskTier
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.kernel.principal import PrincipalContext, PrincipalRef
from tystio.agent.kernel.signing import HmacVerifier
from tystio.agent.platform.clock import wall_clock
from tystio.agent.sdk import MODEL_ACTION, SecurityConfig
from tystio.agent.sdk.security.signing import HmacSigner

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
