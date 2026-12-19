import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from tystio.agent.app import Ed25519Signer, Ed25519Verifier, generate_private_key
from tystio.agent.ext.trust.authoring import ApprovalIssuer
from tystio.agent.sdk import (
    ApprovalLedger,
    ApprovalRequirement,
    ApprovalRequirements,
    AssuranceRegistry,
    Decision,
    MediationDenied,
    OperationKind,
    PolicyLayer,
    PrincipalContext,
    PrincipalRef,
    Runtime,
    SecurityConfig,
    json_adapter,
    snapshot_of,
)

ROUTE = (OperationKind.INVOKE, "refund", "issue")
CLERK = PrincipalRef("user", "clerk")
MANAGER = PrincipalRef("user", "manager")


def now() -> datetime:
    return datetime.now(UTC)


async def issue_refund(request: dict) -> dict:
    return {"refunded": request["amount"]}


async def main() -> None:
    key = generate_private_key()
    ledger = ApprovalLedger(
        verifier=Ed25519Verifier("approvals", key.public_key()),
        clock=now,
        policy_version="v1",
        requirements=ApprovalRequirements(
            {ROUTE: ApprovalRequirement(frozenset({MANAGER}), timedelta(hours=1))}
        ),
    )
    issuer = ApprovalIssuer("approvals", Ed25519Signer("approvals", key), ledger)
    runtime = Runtime.local(
        registry=AssuranceRegistry(),
        verifiers=[],
        policy_layers=[PolicyLayer("shop")],
        security=replace(SecurityConfig.development(), approval_ledger=ledger),
        adapters={ROUTE: json_adapter(issue_refund)},
    )
    principal = PrincipalContext(
        CLERK, PrincipalRef("agent", "desk"), PrincipalRef("service", "api"), "shop"
    )
    payload = {"amount": 120}
    try:
        for attempt in ("before", "after", "again"):
            if attempt == "after":
                request = ledger.request(
                    CLERK, ROUTE, snapshot_of(payload).digest, tenant_id="shop"
                )
                issuer.decide(request, MANAGER, Decision.APPROVED)
            try:
                async with runtime.run(f"run-{attempt}", principal=principal) as ctx:
                    print(attempt, await ctx.invoke(*ROUTE, payload))
            except MediationDenied as denied:
                print(attempt, "denied:", denied.reason)
    finally:
        await runtime.aclose()


asyncio.run(main())
