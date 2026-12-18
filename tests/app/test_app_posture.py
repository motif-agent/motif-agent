from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app_support import MODEL_PERMISSION, TEST_PRINCIPAL, Recorded, secure_kwargs
from motif.agent import App, Module, PostureRefused
from motif.agent.adapters.journal.memory import InMemoryJournal
from motif.agent.app import SigningKeys
from motif.agent.ext.trust.asymmetric import Ed25519Signer, Ed25519Verifier, generate_private_key
from motif.agent.kernel.permission_value import Permission
from motif.agent.sdk import (
    Context,
    ReleaseDecision,
    ReleaseResult,
    SdkError,
    SecurityConfigurationError,
    SecurityPosture,
)
from motif.agent.sdk.audit.emitter import principal_fingerprint
from motif.agent.sdk.execution.runtime import services_of
from motif.agent.sdk.release.gate import GateMode
from motif.agent.sdk.security.config import Protection

TOOL_PERMISSION = Permission("documents", "search")
PERMISSIONS = (MODEL_PERMISSION, TOOL_PERMISSION)
CITED = frozenset({"answer.cited"})


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


def secure(tmp_path: Path, required: frozenset[str] = frozenset(), **overrides: Any) -> App:
    arguments = secure_kwargs(tmp_path, required=required, permissions=PERMISSIONS)
    arguments.update(overrides)
    return App.secure(**arguments)


def test_an_empty_app_is_refused_with_the_local_hint() -> None:
    with pytest.raises(PostureRefused) as refused:
        App()
    message = str(refused.value)
    assert "policy, principals, keys, audit, journal" in message
    assert "for local work use App.development()" in message
    assert isinstance(refused.value, SecurityConfigurationError)


@pytest.mark.parametrize("missing", ["policy", "principals", "keys", "audit", "journal"])
def test_every_missing_secure_requirement_is_named(tmp_path: Path, missing: str) -> None:
    arguments = secure_kwargs(tmp_path)
    del arguments[missing]
    with pytest.raises(PostureRefused, match=missing):
        App.secure(**arguments)


def test_report_mode_is_refused_in_secure(tmp_path: Path) -> None:
    with pytest.raises(PostureRefused, match="report"):
        secure(tmp_path, mode=GateMode.REPORT)
    with pytest.raises(SdkError, match="must be a GateMode member"):
        secure(tmp_path, mode="enforce")


def test_a_volatile_journal_and_a_path_for_audit_are_refused_in_secure(tmp_path: Path) -> None:
    with pytest.raises(SecurityConfigurationError, match="in-memory journal"):
        secure(tmp_path, journal=InMemoryJournal())
    with pytest.raises(PostureRefused, match="AuditSink"):
        secure(tmp_path, audit=str(tmp_path / "audit.jsonl"))


def test_label_keys_must_come_in_pairs() -> None:
    private = generate_private_key()
    with pytest.raises(PostureRefused, match="label_signer"):
        SigningKeys(
            Ed25519Signer("r", private),
            Ed25519Verifier("r", private.public_key()),
            label_signer=Ed25519Signer("l", private),
        )
    keys = SigningKeys(
        Ed25519Signer("r", private),
        Ed25519Verifier("r", private.public_key()),
        Ed25519Signer("l", private),
        Ed25519Verifier("l", private.public_key()),
    )
    assert set(keys.security_fields()) == {
        "receipt_signer",
        "receipt_verifier",
        "label_signer",
        "label_verifier",
    }


def test_secure_has_no_banner(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    app = secure(tmp_path)
    assert capsys.readouterr().err == ""
    assert app.posture is SecurityPosture.SECURE


def test_secure_refuses_development_conveniences_at_declaration(tmp_path: Path) -> None:
    app = secure(tmp_path)
    with pytest.raises(PostureRefused, match="name='resource.action'"):

        @app.tool(key_scope="run", key="query")
        async def by_function_name(query: str) -> str:
            return query

    with pytest.raises(PostureRefused, match="key_scope='explicit'"):

        @app.tool(name="documents.search")
        async def keyless(query: str) -> str:
            return query

    with pytest.raises(PostureRefused, match="name="):

        @app.tool
        async def bare(query: str) -> str:
            return query


def test_secure_accepts_named_keyed_and_explicit_tools(tmp_path: Path) -> None:
    app = secure(tmp_path)

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> str:
        return query

    @app.tool(name="mail.send", key_scope="explicit")
    async def send(to: str) -> str:
        return to

    assert app.runtime.security_report().posture is SecurityPosture.SECURE


def test_a_module_tool_is_refused_at_include_in_secure(tmp_path: Path) -> None:
    app = secure(tmp_path)
    billing = Module("billing")

    @billing.tool(name="invoices.list")
    async def keyless(page: int) -> int:
        return page

    with pytest.raises(PostureRefused, match="key_scope='explicit'"):
        app.include(billing)

    unnamed = Module("reports")

    @unnamed.tool(key_scope="run", key="page")
    async def by_name(page: int) -> int:
        return page

    with pytest.raises(PostureRefused, match="name='resource.action'"):
        app.include(unnamed)


def test_the_matrix_of_development_conveniences_in_secure(tmp_path: Path) -> None:
    refusals: list[str] = []
    attempts: list[Any] = [
        lambda: App.secure(**{**secure_kwargs(tmp_path), "audit": None}),
        lambda: App.secure(**{**secure_kwargs(tmp_path), "mode": GateMode.REPORT}),
        lambda: App.secure(**{**secure_kwargs(tmp_path), "journal": None}),
        lambda: App.secure(),
    ]
    for attempt in attempts:
        with pytest.raises(PostureRefused) as refused:
            attempt()
        refusals.append(str(refused.value))
    app = secure(tmp_path)
    declarations: list[Callable[[], Any]] = [
        lambda: app.tool(name="documents.search")(_keyless),
        lambda: app.tool(key_scope="run", key="query")(_keyless),
    ]
    for declare in declarations:
        with pytest.raises(PostureRefused) as refused:
            declare()
        refusals.append(str(refused.value))
    assert len(set(refusals)) == len(refusals)


async def _keyless(query: str) -> str:
    return query


def test_a_secure_app_runs_with_signed_policy_and_a_durable_journal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sink = Recorded()
    app = secure(tmp_path, CITED, audit=sink)
    app.model("chat-model", echo_model)

    @app.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> bool:
        return bool(evidence)

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        return [f"doc:{query}"]

    @app.agent(requires=["answer.cited"])
    async def chat(ctx: Context, message: str) -> ReleaseResult:
        reply = await ctx.model("chat-model", {"message": message})
        sources = await ctx.tool(search, message)
        return await ctx.release({"answer": reply["text"]}, evidence=sources)

    result = app.run(chat, principal=TEST_PRINCIPAL, message="hi")
    assert result.decision is ReleaseDecision.RELEASE
    report = app.runtime.security_report()
    assert Protection.POLICY_BUNDLE in report.active
    assert Protection.DURABLE_EFFECT_JOURNAL in report.active
    assert Protection.RECEIPT_ASYMMETRIC in report.active
    printed = capsys.readouterr()
    assert "[motif] development" not in printed.err
    assert "value: withheld in the secure posture (dict)" in printed.out
    assert "hello" not in printed.out
    assert sink.events
    requester = TEST_PRINCIPAL.requester.id
    assert requester in {event.principal_id for event in sink.events}
    assert "recorded as given" in report.state_of(Protection.AUDIT).detail


def test_a_secure_app_records_requesters_as_keyed_fingerprints(tmp_path: Path) -> None:
    sink = Recorded()
    key = b"p" * 32
    app = secure(tmp_path, audit=sink, security_options={"audit_principal_key": key})

    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    app.run(plain, principal=TEST_PRINCIPAL)
    seen = {event.principal_id for event in sink.events if event.principal_id is not None}
    assert seen == {principal_fingerprint(key, TEST_PRINCIPAL.requester.id)}
    assert all(value.startswith("hmac:v1:") and len(value) == 40 for value in seen)
    assert principal_fingerprint(b"q" * 32, TEST_PRINCIPAL.requester.id) not in seen
    detail = app.runtime.security_report().state_of(Protection.AUDIT).detail
    assert "recorded as keyed fingerprints" in detail


def test_a_secure_app_blocks_when_the_required_check_fails(tmp_path: Path) -> None:
    app = secure(tmp_path, CITED)
    app.model("chat-model", echo_model)

    @app.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> bool:
        return bool(evidence)

    @app.agent(requires=["answer.cited"])
    async def chat(ctx: Context) -> ReleaseResult:
        reply = await ctx.model("chat-model", {"message": "x"})
        return await ctx.release({"answer": reply["text"]}, evidence=[])

    result = app.run(chat, principal=TEST_PRINCIPAL)
    assert result.decision is ReleaseDecision.BLOCK


def test_secure_uses_the_union_policy_scope_because_the_bundle_is_the_policy(
    tmp_path: Path,
) -> None:
    app = secure(tmp_path)

    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    assert services_of(app.runtime).policy_scope == "union"
    with pytest.raises(SecurityConfigurationError, match="policy_scope"):
        _ = secure(tmp_path, runtime_options={"policy_scope": "agent"}).runtime


def test_security_options_are_refused_when_the_app_is_built(tmp_path: Path) -> None:
    with pytest.raises(SecurityConfigurationError, match="allow_unanchored_state"):
        secure(tmp_path, security_options={"allow_unanchored_state": True})
    with pytest.raises(SdkError, match="not settable here"):
        secure(tmp_path, security_options={"posture": "x"})
    for flag in ("allow_development_keys", "allow_unenforced_release", "allow_static_policy"):
        with pytest.raises(SecurityConfigurationError, match=flag):
            secure(tmp_path, security_options={flag: True})
    with pytest.raises(SecurityConfigurationError, match="audit_principal_key: must be"):
        secure(tmp_path, security_options={"audit_principal_key": b"short"})


def test_secure_agent_requirements_must_be_in_the_bundle(tmp_path: Path) -> None:
    app = secure(tmp_path)

    @app.check("answer.grounded")
    def grounded(value: Any, evidence: list[Any]) -> bool:
        return True

    @app.agent(requires=["answer.grounded"])
    async def chat(ctx: Context) -> int:
        return 1

    with pytest.raises(SdkError, match="requires"):
        app.run(chat, principal=TEST_PRINCIPAL)


def test_the_production_environment_leaves_secure_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MOTIF_ENV", "production")
    app = secure(tmp_path)

    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    assert app.posture is SecurityPosture.SECURE
    with pytest.raises(SecurityConfigurationError, match="MOTIF_ENV=production"):
        App.development(audit=None)
