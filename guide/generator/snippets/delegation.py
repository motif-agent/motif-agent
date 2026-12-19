import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tystio.agent.app import (
    Ed25519Signer,
    Ed25519Verifier,
    FileStateLog,
    Permission,
    PrincipalContext,
    PrincipalRef,
    StateMode,
    generate_private_key,
)
from tystio.agent.ext.replay.guard import FileReplayGuard
from tystio.agent.ext.trust.authoring import DelegationIssuer
from tystio.agent.kernel.principal import DelegationProofVerifier
from tystio.agent.sdk import MODEL_ACTION


def now() -> datetime:
    return datetime.now(UTC)


USER = PrincipalRef("user", "reader")
PLANNER = PrincipalRef("agent", "planner")
WRITER = PrincipalRef("agent", "writer")
CHAT = frozenset({Permission("chat", MODEL_ACTION)})

key = generate_private_key()
issuer = DelegationIssuer("gateway", Ed25519Signer("gateway", key), now, timedelta(minutes=5))

with tempfile.TemporaryDirectory() as directory:
    with FileStateLog(Path(directory) / "replay.state") as log:
        guard = FileReplayGuard(log, now, state_mode=StateMode.BOOTSTRAP)
        proofs = DelegationProofVerifier(
            {"gateway": Ed25519Verifier("gateway", key.public_key())}, now, replay_guard=guard
        )
        proof = issuer.issue(USER, PLANNER, WRITER, "workspace", scope=CHAT)
        principal = PrincipalContext(
            requester=USER,
            actor=WRITER,
            service=PrincipalRef("service", "api"),
            tenant_id="workspace",
            delegation_chain=(PLANNER,),
            delegation_proofs=(proof,),
        )
        print("first run", proofs.violation(principal, "run-1"))
        print("same run", proofs.violation(principal, "run-1"))
        print("another run", proofs.violation(principal, "run-2"))
        print("scope", proofs.scope_of(principal) == CHAT)
