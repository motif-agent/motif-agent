from pathlib import Path
from typing import Any

import pytest

from app_support import TEST_PRINCIPAL, secure_kwargs
from motif.agent import App
from motif.agent.sdk import (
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

GROUNDED = "answer.grounded"


def secure_app(tmp_path: Path, *, required: frozenset[str] = frozenset()) -> App:
    app = App.secure(**secure_kwargs(tmp_path, required=required))

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    return app


async def test_a_secure_app_refuses_to_run_as_the_default_principal(tmp_path: Path) -> None:
    app = secure_app(tmp_path)
    with pytest.raises(SecurityConfigurationError, match="principal of the caller"):
        await app.arun("plain")
    assert await app.arun("plain", principal=TEST_PRINCIPAL) == 1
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

    async def plain(ctx: Context) -> int:
        return 1

    agents.register("plain", plain)
    store = InMemoryRunStore()
    journal = app.runtime._security.journal
    backend = JournaledBackend(app.runtime, agents, journal=journal, store=store)
    with pytest.raises(SecurityConfigurationError, match="ExecutionRequest"):
        await backend.run(ExecutionRequest("r1", "plain", {}))
    assert store.load("r1") is None
    result = await backend.run(ExecutionRequest("r2", "plain", {}, principal=TEST_PRINCIPAL))
    assert result.output == 1


def test_the_fastapi_extension_needs_a_principal_function_in_the_secure_posture(
    tmp_path: Path,
) -> None:
    fastapi = pytest.importorskip("fastapi")
    from motif.agent.ext.fastapi import install

    runtime = secure_app(tmp_path).runtime
    with pytest.raises(SecurityConfigurationError, match="install: the SECURE posture"):
        install(fastapi.FastAPI(), runtime)
    install(fastapi.FastAPI(), runtime, principal=lambda request: TEST_PRINCIPAL)
    install(fastapi.FastAPI(), Runtime.development())


def test_an_output_gate_on_a_secure_runtime_checks_as_the_given_principal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MOTIF_ENV", "production")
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
    async def plain(ctx: Context) -> int:
        return 1

    assert await app.arun("plain") == 1
