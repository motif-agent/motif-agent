from collections.abc import Awaitable, Callable
from pathlib import Path

from motif.agent.app import (
    App,
    Ed25519Signer,
    Ed25519Verifier,
    FileEffectJournal,
    JsonlAuditSink,
    Permission,
    PolicyHolder,
    PrincipalRef,
    SigningKeys,
    StaticDirectory,
    private_key_from_pem,
    require_secure_posture,
)
from motif.agent.sdk import MODEL_ACTION, Context, ReleaseResult


def build_app(
    data: Path,
    policy: PolicyHolder,
    receipt_key_pem: bytes,
    complete: Callable[[dict], Awaitable[dict]],
) -> App:
    private_key = private_key_from_pem(receipt_key_pem)
    model_access = frozenset({Permission("chat", MODEL_ACTION)})
    directory = StaticDirectory(tenants={
        "workspace": {
            PrincipalRef("user", "reader"): model_access,
            PrincipalRef("agent", "assistant"): model_access,
            PrincipalRef("service", "api"): model_access,
        },
    })
    app = App.secure(
        policy=policy,
        principals=directory,
        keys=SigningKeys(
            Ed25519Signer("receipt", private_key),
            Ed25519Verifier("receipt", private_key.public_key()),
        ),
        audit=JsonlAuditSink(data / "audit.jsonl"),
        journal=FileEffectJournal(data / "effects.journal"),
        summary=False,
    )
    app.model("chat", complete)

    @app.check("answer.present")
    def answer_present(value: dict, evidence: list) -> bool:
        answer = value.get("answer")
        return isinstance(answer, str) and bool(answer.strip())

    @app.agent
    async def answer(ctx: Context, topic: str) -> ReleaseResult:
        candidate = await ctx.model("chat", {"topic": topic})
        return await ctx.release(candidate)

    require_secure_posture(app)
    return app


def load_policy(bundle_bytes: bytes, public_key_pem: bytes) -> PolicyHolder:
    from motif.agent.kernel.policy.codec import decode_bundle
    from motif.agent.ext.trust.asymmetric import public_key_from_pem

    trusted_key = public_key_from_pem(public_key_pem)
    holder = PolicyHolder(Ed25519Verifier("policy", trusted_key), minimum_version=1)
    holder.offer(decode_bundle(bundle_bytes))
    return holder
