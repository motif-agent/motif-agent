import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app_support import BUNDLE_KEY, MODEL_PERMISSION, TEST_PRINCIPAL, Recorded, secure_kwargs
from tystio.agent import App
from tystio.agent.ext.trust.authoring import seal
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.kernel.policy.bundle import PolicyBundle, RiskTier
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.sdk import Context, ReleaseDecision, ReleaseResult
from tystio.agent.sdk.security.signing import HmacSigner


def successor(version: int) -> PolicyBundle:
    now = datetime.now(UTC)
    return seal(
        HmacSigner(BUNDLE_KEY),
        PolicyBundle(
            bundle_id="central",
            version=version,
            issued_at=now,
            soft_expires_at=now + timedelta(hours=1),
            hard_expires_at=now + timedelta(hours=4),
            layers=(PolicyLayer("org"),),
            default_risk=RiskTier.LOW,
        ),
    )


def versions_of(sink: Recorded, event_type: AuditEventType) -> list[str | None]:
    return [event.policy_version for event in sink.events if event.event_type is event_type]


async def test_a_bundle_accepted_during_a_run_decides_the_rest_of_that_run(
    tmp_path: Path,
) -> None:
    sink = Recorded()
    arguments = secure_kwargs(tmp_path, permissions=(MODEL_PERMISSION,), sink=sink)
    holder = arguments["policy"]
    app = App.secure(**arguments, summary=False)
    answered = asyncio.Event()
    swapped = asyncio.Event()

    async def complete(request: dict[str, object]) -> dict[str, str]:
        answered.set()
        await swapped.wait()
        return {"answer": "ok"}

    app.model("chat-model", complete)

    @app.agent
    async def answer(ctx: Context) -> ReleaseResult:
        return await ctx.release(await ctx.model("chat-model", {}))

    try:
        running = asyncio.create_task(app.arun("answer", principal=TEST_PRINCIPAL))
        await answered.wait()
        holder.offer(successor(2))
        swapped.set()
        result = await running
    finally:
        await app.aclose()

    assert result.decision is ReleaseDecision.RELEASE
    assert versions_of(sink, AuditEventType.OPERATION_AUTHORIZED) == ["bundle:central@1"]
    assert versions_of(sink, AuditEventType.RELEASE_DECIDED) == ["bundle:central@2"]
