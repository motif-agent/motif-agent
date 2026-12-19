import json
import os
import warnings
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import pytest

from app_support import Recorded
from tystio.agent import App, Module, PostureRefused
from tystio.agent.kernel.operation import MediationDenied
from tystio.agent.sdk import (
    Context,
    EffectKeyRequired,
    ReleaseDecision,
    ReleaseResult,
    SdkError,
    SdkWarning,
    SecurityConfigurationError,
    SecurityPosture,
)
from tystio.agent.sdk.agents.nodes import node_spec_of
from tystio.agent.sdk.execution.runtime import services_of


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


def development(**options: Any) -> App:
    options.setdefault("audit", None)
    options.setdefault("banner", False)
    return App.development(**options)


def test_the_package_exports_the_app_api_lazily() -> None:
    import tystio.agent as package

    assert package.App is App
    assert package.Module is Module
    assert package.PostureRefused is PostureRefused
    with pytest.raises(AttributeError, match="no attribute 'Nope'"):
        package.__getattr__("Nope")


def test_the_readme_quick_start_shape_runs_and_releases(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = development()
    app.model("chat-model", echo_model)

    @app.agent
    async def chat_agent(ctx: Context, message: str) -> ReleaseResult:
        reply = await ctx.model("chat-model", {"message": message})
        return await ctx.release({"answer": reply["text"]})

    result = app.run(chat_agent, message="hi")
    assert result.decision is ReleaseDecision.RELEASE
    assert result.value == {"answer": "hello, hi"}
    out = capsys.readouterr().out
    assert "decision: release" in out
    assert 'value: {"answer": "hello, hi"}' in out
    assert "trace:" not in out


async def test_arun_runs_by_name_and_with_a_given_run_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = development()
    app.model("chat-model", echo_model)

    @app.agent
    async def chat(ctx: Context, message: str) -> ReleaseResult:
        reply = await ctx.model("chat-model", {"message": message})
        return await ctx.release({"answer": reply["text"], "run": ctx.run_id})

    result = await app.arun("chat", run_id="fixed-run", message="a")
    assert result.value["run"] == "fixed-run"
    first = await app.arun("chat", message="b")
    second = await app.arun("chat", message="b")
    assert first.value["run"] != second.value["run"]
    assert len(first.value["run"]) == 32
    assert "[tystio] run fixed-run" in capsys.readouterr().out


async def test_an_unknown_agent_name_lists_the_available_ones() -> None:
    app = development()

    @app.agent
    async def known(ctx: Context) -> dict[str, int]:
        return {"n": 1}

    with pytest.raises(SdkError, match=r"unknown agent 'nope'; available: \['known'\]"):
        await app.arun("nope")


def test_a_plain_return_value_is_returned_and_summarised(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = development()

    @app.agent
    async def plain(ctx: Context, n: int) -> dict[str, int]:
        return {"doubled": n * 2}

    assert app.run(plain, n=2) == {"doubled": 4}
    assert 'result: {"doubled": 4}' in capsys.readouterr().out


def test_the_summary_can_be_silenced(capsys: pytest.CaptureFixture[str]) -> None:
    app = development(summary=False)

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    assert app.run(plain) == 1
    assert capsys.readouterr().out == ""


def test_the_summary_shows_diagnostics_and_unenforced_releases(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = development(mode="report")

    @app.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> str:
        return "no_source"

    @app.agent(requires=["answer.cited"])
    async def chat(ctx: Context) -> ReleaseResult:
        return await ctx.release({"answer": "x"})

    result = app.run(chat)
    assert result.unenforced is not None
    out = capsys.readouterr().out
    assert "unenforced: " in out
    assert "decision: release" in out

    enforced = development()

    @enforced.check("answer.cited")
    def enforced_cited(value: Any, evidence: list[Any]) -> str:
        return "no_source"

    @enforced.agent(requires=["answer.cited"])
    async def enforced_chat(ctx: Context) -> ReleaseResult:
        return await ctx.release({"answer": "x"})

    blocked = enforced.run(enforced_chat)
    assert blocked.decision is ReleaseDecision.BLOCK
    assert "diagnostic: no_source" in capsys.readouterr().out


async def test_run_inside_a_running_loop_points_to_arun() -> None:
    app = development()

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    with pytest.raises(SdkError, match=r"await app\.arun\(\.\.\.\)"):
        app.run(plain)
    assert await app.arun(plain) == 1


def test_a_tool_is_called_through_ctx_tool_with_a_declared_key() -> None:
    app = development()
    calls: list[str] = []

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        calls.append(query)
        return [f"doc:{query}"]

    @app.agent
    async def lookup(ctx: Context, query: str) -> list[str]:
        return await ctx.tool(search, query)

    assert app.run(lookup, query="cats") == ["doc:cats"]
    spec = node_spec_of(search)
    assert spec is not None and spec.route is not None
    assert spec.route[1:] == ("documents", "search")
    assert calls == ["cats"]


def test_a_tool_without_a_name_uses_the_function_name_in_development() -> None:
    app = development()

    @app.tool
    async def fetch_page(url: str) -> str:
        return url

    spec = node_spec_of(fetch_page)
    assert spec is not None and spec.route is not None
    assert spec.route[1:] == ("fetch_page", "call")

    @app.agent
    async def go(ctx: Context) -> str:
        first = await ctx.tool(fetch_page, "a")
        second = await ctx.tool(fetch_page, "a")
        return first + second

    assert app.run(go) == "aa"


def test_a_tool_name_must_be_resource_dot_action() -> None:
    app = development()
    with pytest.raises(SdkError, match="must be 'resource.action'"):

        @app.tool(name="search")
        async def search(query: str) -> str:
            return query


def test_a_duplicate_tool_route_is_refused() -> None:
    app = development()

    @app.tool(name="documents.search")
    async def first(query: str) -> str:
        return query

    with pytest.raises(SdkError, match="already registered"):

        @app.tool(name="documents.search")
        async def second(query: str) -> str:
            return query


def test_an_explicit_key_scope_needs_an_effect_id() -> None:
    app = development()

    @app.tool(name="mail.send", key_scope="explicit")
    async def send(to: str) -> str:
        return to

    @app.agent
    async def notify(ctx: Context) -> str:
        return await ctx.tool(send, "a@example.com", effect_id="mail-1")

    assert app.run(notify) == "a@example.com"


def test_unregistered_paths_stay_denied() -> None:
    app = development()

    @app.agent
    async def stray(ctx: Context) -> Any:
        return await ctx.model("nobody", {})

    with pytest.raises(MediationDenied) as denied:
        app.run(stray)
    assert denied.value.reason == "unregistered_operation"


def test_importing_a_decorated_module_opens_no_path_on_another_app() -> None:
    first = development()

    @first.tool(name="files.read")
    async def read(path: str) -> str:
        return path

    second = development()

    @second.tool(name="files.list")
    async def listing(path: str) -> str:
        return path

    @second.agent
    async def attempt(ctx: Context) -> str:
        return await ctx.tool(read, "x")

    with pytest.raises(MediationDenied) as denied:
        second.run(attempt)
    assert denied.value.reason == "unregistered_operation"


def test_a_registration_after_the_first_run_is_refused() -> None:
    app = development()

    @app.agent
    async def early(ctx: Context) -> int:
        return 1

    app.run(early)
    with pytest.raises(SdkError, match="already built"):

        @app.agent
        async def late(ctx: Context) -> int:
            return 2


def test_models_must_be_unique_async_functions() -> None:
    app = development()
    app.model("chat-model", echo_model)
    with pytest.raises(SdkError, match="already registered"):
        app.model("chat-model", echo_model)
    with pytest.raises(SdkError, match="async function"):
        app.model("sync", cast(Any, lambda request: request))
    with pytest.raises(SdkError, match="non-empty"):
        app.model("", echo_model)


def test_blocks_can_grant_checks_and_appear_in_the_catalog() -> None:
    app = development()

    @app.check("text.short")
    def short(value: Any, evidence: list[Any]) -> bool:
        return len(value["text"]) < 5

    @app.block(grants=["text.short"])
    async def draft(ctx: Context, text: str) -> dict[str, str]:
        return {"text": text}

    @app.agent
    async def write(ctx: Context, text: str) -> dict[str, str]:
        return await draft(ctx, text)

    assert app.run(write, text="ok") == {"text": "ok"}
    with pytest.raises(SdkError, match="text.short"):
        app.run(write, text="far too long")
    assert [spec.name for f in app.agent_app().catalog if (spec := node_spec_of(f))] == ["draft"]


def test_a_development_app_warns_about_a_check_nobody_requires() -> None:
    app = development()

    @app.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> bool:
        return True

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    with pytest.warns(SdkWarning, match="never required"):
        app.run(plain)

    quiet = development(require=["answer.cited"])

    @quiet.check("answer.cited")
    def cited_again(value: Any, evidence: list[Any]) -> bool:
        return True

    @quiet.agent
    async def other(ctx: Context) -> int:
        return 1

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        quiet.run(other)


def test_development_writes_the_audit_log_to_the_default_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    app = App.development()
    assert (
        capsys.readouterr().err.strip()
        == "[tystio] development posture: not a production protection level"
    )
    assert app.posture is SecurityPosture.DEVELOPMENT

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    app.run(plain, run_id="logged")
    log = tmp_path / ".tystio" / "audit.jsonl"
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert {line["run_id"] for line in lines} == {"logged"}
    assert f"--spans {Path('.tystio/spans.jsonl')} --run logged" in capsys.readouterr().out
    assert (tmp_path / ".tystio" / "spans.jsonl").is_file()
    assert app.span_path == Path(".tystio/spans.jsonl")
    assert app.audit_path == Path(".tystio/audit.jsonl")


def test_a_custom_audit_sink_and_path_are_accepted(tmp_path: Path) -> None:
    sink = Recorded()
    app = development(audit=sink)

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    app.run(plain)
    assert sink.events
    assert app.audit_path is None
    custom = development(audit=tmp_path / "logs" / "a.jsonl")
    assert custom.audit_path == tmp_path / "logs" / "a.jsonl"
    with pytest.raises(SdkError, match="not an AuditSink"):
        development(audit=cast(Any, object()))


def test_the_banner_can_be_suppressed(capsys: pytest.CaptureFixture[str]) -> None:
    App.development(audit=None, banner=False)
    assert capsys.readouterr().err == ""
    App.development(audit=None)
    assert "development posture" in capsys.readouterr().err


def test_development_with_a_durable_journal_requires_tool_keys(tmp_path: Path) -> None:
    from tystio.agent.ext.storage.journal import FileEffectJournal

    app = development(journal=FileEffectJournal(tmp_path / "j.log"))

    @app.tool
    async def keyless(url: str) -> str:
        return url

    with pytest.raises(EffectKeyRequired, match="declare no key"):
        _ = app.runtime


def test_runtime_options_reach_runtime_local_and_reserved_ones_are_refused() -> None:
    app = development(runtime_options={"policy_scope": "union"})

    @app.agent
    async def plain(ctx: Context) -> int:
        return 1

    assert services_of(app.runtime).policy_scope == "union"
    for options, message in (
        ({"audit": None}, "are set by the App"),
        ({"nonsense": 1}, "are not Runtime.local options"),
    ):
        with pytest.raises(SdkError, match=message):
            development(runtime_options=options)


def test_extra_adapters_and_registry_come_through_runtime_options() -> None:
    from tystio.agent.kernel.operation import OperationKind
    from tystio.agent.sdk import MODEL_ACTION, AssuranceRegistry, json_adapter

    route = (OperationKind.MODEL_CALL, "raw", MODEL_ACTION)
    app = development(
        runtime_options={
            "adapters": {route: json_adapter(echo_model)},
            "registry": AssuranceRegistry(),
        }
    )

    @app.agent
    async def call(ctx: Context) -> Any:
        return await ctx.model("raw", {"message": "x"})

    assert app.run(call) == {"text": "hello, x"}


def test_production_environment_refuses_development(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TYSTIO_ENV", " Production ")
    with pytest.raises(SecurityConfigurationError, match="App.secure"):
        App.development(audit=None)
    monkeypatch.setenv("TYSTIO_ENV", "staging")
    App.development(audit=None, banner=False)
    monkeypatch.delenv("TYSTIO_ENV")
    assert "TYSTIO_ENV" not in os.environ


def test_the_renamed_environment_variable_refuses_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TYSTIO_ENV", raising=False)
    monkeypatch.setenv("MOTIF_ENV", "production")
    with pytest.raises(SecurityConfigurationError, match="MOTIF_ENV: was renamed to TYSTIO_ENV"):
        App.development(audit=None, banner=False, summary=False)


def test_production_environment_refuses_the_development_runtime_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tystio.agent.sdk import Runtime

    monkeypatch.setenv("TYSTIO_ENV", "production")
    with pytest.raises(SecurityConfigurationError, match="TYSTIO_ENV=production"):
        Runtime.development()
    monkeypatch.setenv("TYSTIO_ENV", "staging")
    assert Runtime.development().posture is SecurityPosture.DEVELOPMENT


def test_production_environment_refuses_every_development_posture_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tystio.agent.sdk import (
        AssuranceRegistry,
        GateMode,
        OutputGate,
        Runtime,
        SecurityConfig,
        SecurityConfigurationError,
        Verdict,
        verifier,
    )

    @verifier("demo.ok")
    def ok(subject: Any, evidence: Any) -> Verdict:
        return Verdict.PASS

    monkeypatch.setenv("TYSTIO_ENV", "production")
    builds = (
        lambda: Runtime.local(
            registry=AssuranceRegistry(), verifiers=[], security=SecurityConfig.development()
        ),
        lambda: OutputGate(verifiers=[ok]),
        lambda: OutputGate(verifiers=[ok], mode=GateMode.REPORT),
    )
    for build in builds:
        with pytest.raises(SecurityConfigurationError, match="OutputGate\\(runtime=...\\)"):
            build()


def test_the_requires_of_an_agent_build_the_release_policy() -> None:
    app = development()

    @app.check("answer.cited")
    def cited(value: Any, evidence: list[Any]) -> bool:
        return bool(evidence)

    @app.agent(requires=["answer.cited"])
    async def strict(ctx: Context) -> ReleaseResult:
        return await ctx.release({"a": 1}, evidence=[])

    @app.agent
    async def lenient(ctx: Context) -> ReleaseResult:
        return await ctx.release({"a": 1})

    assert app.run(strict).decision is ReleaseDecision.BLOCK
    assert app.run(lenient).decision is ReleaseDecision.RELEASE


def test_agent_calls_scopes_accept_registered_tools() -> None:
    app = development()

    @app.tool(name="docs.read")
    async def read(path: str) -> str:
        return path

    @app.tool(name="docs.write")
    async def write(path: str) -> str:
        return path

    @app.agent(calls=[read])
    async def reader(ctx: Context) -> str:
        await ctx.tool(read, "a")
        return await ctx.tool(write, "a")

    with pytest.raises(MediationDenied):
        app.run(reader)


async def by_run_id(ctx: Context, run_id: str) -> str:
    return run_id


async def by_principal(ctx: Context, principal: str) -> str:
    return principal


@pytest.mark.parametrize(
    ("function", "taken"), [(by_run_id, "run_id"), (by_principal, "principal")]
)
def test_an_agent_parameter_that_run_keeps_for_itself_is_refused_when_registered(
    function: Callable[..., Awaitable[str]], taken: str
) -> None:
    app = App.development(audit=None, banner=False)
    with pytest.raises(SdkError, match=f"takes \\['{taken}'\\].*rename the parameter"):
        app.agent(function)
