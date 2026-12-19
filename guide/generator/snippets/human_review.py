import asyncio
from datetime import UTC, datetime, timedelta

from tystio.agent.app import Ed25519Signer, Ed25519Verifier, generate_private_key
from tystio.agent.ext.trust.authoring import ApprovalIssuer
from tystio.agent.ext.trust.human_review import HumanReviewVerifier, review_evidence, review_route
from tystio.agent.sdk import (
    ApprovalLedger,
    ApprovalRequirement,
    ApprovalRequirements,
    Decision,
    PrincipalContext,
    PrincipalRef,
    Runtime,
)

REVIEWED = "answer.reviewed"
WRITER = PrincipalRef("user", "writer")
EDITOR = PrincipalRef("user", "editor")
PRINCIPAL = PrincipalContext(
    WRITER, PrincipalRef("agent", "drafter"), PrincipalRef("service", "api"), "news"
)


def now() -> datetime:
    return datetime.now(UTC)


async def main() -> None:
    key = generate_private_key()
    ledger = ApprovalLedger(
        verifier=Ed25519Verifier("reviews", key.public_key()),
        clock=now,
        policy_version="v1",
        requirements=ApprovalRequirements(
            {review_route(REVIEWED): ApprovalRequirement(frozenset({EDITOR}), timedelta(days=1))}
        ),
    )
    issuer = ApprovalIssuer("reviews", Ed25519Signer("reviews", key), ledger)
    review = HumanReviewVerifier(ledger, REVIEWED, "an editor read the draft")
    runtime = Runtime.development(verifiers=[review], require=[REVIEWED])
    draft = {"headline": "Library opens on Sundays"}

    async def release(run_id: str, evidence: list) -> None:
        async with runtime.run(run_id, principal=PRINCIPAL) as ctx:
            result = await ctx.release(draft, evidence=evidence)
            print(run_id, result.decision, [d.code for d in result.diagnostics])

    try:
        await release("no-review", [])
        request = review.request_review(PRINCIPAL, draft)
        evidence = [review_evidence(request.request_id, PRINCIPAL)]
        await release("pending", evidence)
        issuer.decide(request, EDITOR, Decision.APPROVED)
        await release("approved", evidence)
        await release("reused", evidence)
    finally:
        await runtime.aclose()


asyncio.run(main())
