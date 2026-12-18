from datetime import UTC, datetime, timedelta

from motif.agent.app import Ed25519Signer, Permission, PolicyBundle, PolicyLayer, seal
from motif.agent.kernel.policy.codec import encode_bundle
from motif.agent.sdk import MODEL_ACTION


def sign_policy(policy_signer: Ed25519Signer, version: int) -> bytes:
    now = datetime.now(UTC)
    bundle = PolicyBundle(
        bundle_id="support",
        version=version,
        issued_at=now,
        soft_expires_at=now + timedelta(days=7),
        hard_expires_at=now + timedelta(days=8),
        layers=(
            PolicyLayer(
                "support",
                required_dimensions=frozenset({"answer.present"}),
                allowed_permissions=frozenset({Permission("chat", MODEL_ACTION)}),
            ),
        ),
    )
    return encode_bundle(seal(policy_signer, bundle))
