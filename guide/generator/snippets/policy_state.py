import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tystio.agent.app import (
    Ed25519Signer,
    FileStateLog,
    Permission,
    PolicyBundle,
    PolicyHolder,
    PolicyLayer,
    StateMode,
    generate_private_key,
    seal,
)
from tystio.agent.ext.trust.asymmetric import KeyRing, KeyRingVerifier
from tystio.agent.ext.trust.authoring import approve_relaxation
from tystio.agent.kernel.policy.bundle import BundleRejected
from tystio.agent.sdk import MODEL_ACTION

CHAT = Permission("chat", MODEL_ACTION)
SEARCH = Permission("search", "query")


def now() -> datetime:
    return datetime.now(UTC)


def bundle(version: int, allowed: frozenset[Permission]) -> PolicyBundle:
    issued = now()
    return PolicyBundle(
        bundle_id="support",
        version=version,
        issued_at=issued,
        soft_expires_at=issued + timedelta(days=7),
        hard_expires_at=issued + timedelta(days=8),
        layers=(PolicyLayer("support", allowed_permissions=allowed),),
    )


old_key, new_key, relax_key = (generate_private_key() for _ in range(3))
ring = KeyRing()
ring.add("policy-1", old_key.public_key(), not_before=now() - timedelta(days=30))
ring.add("policy-2", new_key.public_key(), not_before=now() - timedelta(minutes=1))
ring.retire("policy-1", not_after=now() + timedelta(days=1))
policy_keys = KeyRingVerifier(ring, now)
relax_ring = KeyRing()
relax_ring.add("relax-1", relax_key.public_key(), not_before=now() - timedelta(minutes=1))
relaxations = KeyRingVerifier(relax_ring, now)

signer = Ed25519Signer("policy-2", new_key)
relaxer = Ed25519Signer("relax-1", relax_key)


def open_holder(log: FileStateLog, mode: StateMode) -> PolicyHolder:
    return PolicyHolder(
        policy_keys,
        relaxation_verifier=relaxations,
        minimum_version=1,
        state_log=log,
        state_mode=mode,
    )


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "policy.state"
    first = seal(signer, bundle(1, frozenset({CHAT})))
    second = seal(signer, bundle(2, frozenset({CHAT})))
    with FileStateLog(path) as log:
        holder = open_holder(log, StateMode.BOOTSTRAP)
        holder.offer(first)
        holder.offer(second)

    with FileStateLog(path) as log:
        restarted = open_holder(log, StateMode.RESTORE)
        print("restored version", restarted.current.version)
        try:
            restarted.offer(first)
        except BundleRejected as rejected:
            print("older bundle:", rejected.reason)

        wider = seal(signer, bundle(3, frozenset({CHAT, SEARCH})))
        try:
            restarted.offer(wider)
        except BundleRejected as rejected:
            print("wider bundle:", rejected.reason)
        restarted.offer(wider, approve_relaxation(relaxer, second, wider))
        print("active version", restarted.current.version)
        ring.revoke("policy-2")
        try:
            restarted.offer(seal(signer, bundle(4, frozenset({CHAT}))))
        except BundleRejected as rejected:
            print("revoked key:", rejected.reason)
