from pathlib import Path
from typing import Any

import pytest

from app_support import TEST_PRINCIPAL, secure_kwargs
from tystio.agent import App
from tystio.agent.sdk import (
    AgentRegistry,
    Context,
    ExecutionRequest,
    InMemoryRunStore,
    JournaledBackend,
    OutputGate,
    ReleaseDecision,
    Runtime,
    SecurityConfigurationError,
    Verdict,
)
from tystio.agent.sdk.execution.frame import frame_of
from tystio.agent.sdk.execution.runtime import services_of

GROUNDED = "answer.grounded"


def secure_app(tmp_path: Path, *, required: frozenset[str] = frozenset()) -> App:
    app = App.secure(**secure_kwargs(tmp_path, required=required))

    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    return app


async def test_a_secure_app_refuses_to_run_as_the_default_principal(tmp_path: Path) -> None:
    app = secure_app(tmp_path)
    with pytest.raises(SecurityConfigurationError, match="principal of the caller"):
        await app.arun("plain")
    assert await app.arun("plain", principal=TEST_PRINCIPAL) is None
    assert app.runtime.suspended_runs() == ()


async def test_a_secure_runtime_refuses_the_default_principal_before_it_opens_a_run(
    tmp_path: Path,
) -> None:
    runtime = secure_app(tmp_path).runtime
    with pytest.raises(SecurityConfigurationError, match="principal of the caller"):
        async with runtime.run("r1"):
            pass
    async with runtime.run("r1", TEST_PRINCIPAL) as ctx:
        assert ctx.principal == TEST_PRINCIPAL


async def test_a_secure_backend_refuses_before_it_stores_the_run(tmp_path: Path) -> None:
    app = secure_app(tmp_path)
    agents = AgentRegistry()

    async def plain(ctx: Context) -> None:
        return None

    agents.register("plain", plain)
    store = InMemoryRunStore()
    journal = services_of(app.runtime).journal
    backend = JournaledBackend(app.runtime, agents, journal=journal, store=store)
    with pytest.raises(SecurityConfigurationError, match="ExecutionRequest"):
        await backend.run(ExecutionRequest("r1", "plain", {}))
    assert store.load("r1") is None
    result = await backend.run(ExecutionRequest("r2", "plain", {}, principal=TEST_PRINCIPAL))
    assert result.output is None


def test_the_fastapi_extension_needs_a_principal_function_in_the_secure_posture(
    tmp_path: Path,
) -> None:
    fastapi = pytest.importorskip("fastapi")
    from tystio.agent.ext.integrations.fastapi import install

    runtime = secure_app(tmp_path).runtime
    with pytest.raises(SecurityConfigurationError, match="install: the SECURE posture"):
        install(fastapi.FastAPI(), runtime)
    install(fastapi.FastAPI(), runtime, principal=lambda request: TEST_PRINCIPAL)
    install(fastapi.FastAPI(), Runtime.development())


def test_an_output_gate_on_a_secure_runtime_checks_as_the_given_principal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TYSTIO_ENV", "production")
    app = App.secure(**secure_kwargs(tmp_path, required=frozenset({GROUNDED})))

    @app.check(GROUNDED)
    def grounded(value: Any, evidence: list[Any]) -> Verdict:
        return Verdict.PASS if evidence else Verdict.FAIL

    gate = OutputGate(runtime=app.runtime)
    with pytest.raises(SecurityConfigurationError, match="OutputGate.check"):
        gate.check({"answer": "x"}, evidence=[{"doc": 1}])
    result = gate.check({"answer": "x"}, evidence=[{"doc": 1}], principal=TEST_PRINCIPAL)
    assert result.decision is ReleaseDecision.RELEASE


async def test_the_development_posture_keeps_the_default_principal() -> None:
    runtime = Runtime.development()
    async with runtime.run("r1") as ctx:
        assert ctx.principal.tenant_id == "local-tenant"
    app = App.development(audit=None, banner=False, summary=False, trace=False)

    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    assert await app.arun("plain") is None


async def test_a_new_policy_bundle_reverifies_instead_of_trusting_older_receipts(
    tmp_path: Path,
) -> None:
    from datetime import UTC, datetime, timedelta

    from app_support import BUNDLE_KEY
    from tystio.agent.ext.trust.authoring import seal
    from tystio.agent.kernel.policy.bundle import PolicyBundle, RiskTier
    from tystio.agent.kernel.policy.layers import PolicyLayer
    from tystio.agent.kernel.receipts import ReceiptState
    from tystio.agent.sdk.security.signing import HmacSigner

    kwargs = secure_kwargs(tmp_path, required=frozenset({GROUNDED}))
    app = App.secure(**kwargs)
    calls: list[int] = []

    @app.check(GROUNDED)
    def grounded(value: Any, evidence: list[Any]) -> Verdict:
        calls.append(1)
        return Verdict.PASS

    holder = kwargs["policy"]
    runtime = app.runtime
    now = datetime.now(UTC)
    async with runtime.run("r1", TEST_PRINCIPAL) as ctx:
        await ctx.verify(GROUNDED, {"a": 1})
        first = frame_of(ctx).invocation.held[-1]
        holder.offer(
            seal(
                HmacSigner(BUNDLE_KEY),
                PolicyBundle(
                    bundle_id="central",
                    version=2,
                    issued_at=now,
                    soft_expires_at=now + timedelta(hours=1),
                    hard_expires_at=now + timedelta(hours=4),
                    layers=(PolicyLayer("org", required_dimensions=frozenset({GROUNDED})),),
                    default_risk=RiskTier.LOW,
                ),
            )
        )
        assert services_of(runtime).authority.standing_of(first) is ReceiptState.POLICY_MISMATCH
        result = await ctx.release({"a": 1})
    assert result.decision is ReleaseDecision.RELEASE
    assert len(calls) == 2
