"""A SECURE production assembly written against public imports only (measured in the DX report)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from motif.agent.app import (
    App,
    Ed25519Signer,
    Ed25519Verifier,
    FileEffectJournal,
    JsonlAuditSink,
    Permission,
    PolicyBundle,
    PolicyHolder,
    PolicyLayer,
    PrincipalRef,
    SigningKeys,
    StaticDirectory,
    generate_private_key,
    seal,
)
from motif.agent.sdk import MODEL_ACTION


def build_secure_app(data: Path, users: list[str], required: set[str]) -> App:
    policy_key, receipt_key = generate_private_key(), generate_private_key()
    policy = PolicyHolder(Ed25519Verifier("policy", policy_key.public_key()))
    now = datetime.now(UTC)
    layer = PolicyLayer("prod", required_dimensions=frozenset(required))
    expiry = (now + timedelta(days=1), now + timedelta(days=7))
    bundle = PolicyBundle("prod", 1, now, *expiry, (layer,))
    policy.offer(seal(Ed25519Signer("policy", policy_key), bundle))
    principals = [PrincipalRef("service", "api"), PrincipalRef("agent", "assistant")]
    held = frozenset({Permission("chat-model", MODEL_ACTION)})
    grants = {ref: held for ref in principals + [PrincipalRef("user", u) for u in users]}
    return App.secure(
        policy=policy,
        principals=StaticDirectory(tenants={"acme": grants}),
        keys=SigningKeys(
            Ed25519Signer("receipt", receipt_key),
            Ed25519Verifier("receipt", receipt_key.public_key()),
        ),
        audit=JsonlAuditSink(data / "audit.jsonl"),
        journal=FileEffectJournal(data / "effects.journal"),
        summary=False,
    )
