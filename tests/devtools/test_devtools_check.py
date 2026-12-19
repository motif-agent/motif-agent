import io
import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from devtools_support import CHAT_APP, ModuleWriter, module_writer
from tystio.agent.cli.commands import main
from tystio.agent.sdk import Runtime
from tystio.agent.sdk.security.assembly import ClosedEffectJournal
from tystio.agent.sdk.security.config import (
    Protection,
    ProtectionState,
    ProtectionStatus,
    SecurityPosture,
    SecurityReport,
)

POLICY_APP = """
from typing import Any

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import (
    Context,
    Diagnostic,
    ReleaseResult,
    Runtime,
    Verdict,
    VerificationResult,
    agent,
    verifier,
)

TONE = "demo.tone"


@verifier(TONE)
def polite(subject: Any, evidence: Any) -> VerificationResult:
    return VerificationResult(Verdict.FAIL, (Diagnostic("too_rude"),))


@agent(requires=[TONE])
async def strict(ctx: Context, text: str) -> ReleaseResult:
    await ctx.verify(TONE, {"text": text})
    return await ctx.release({"text": text})


def build() -> AgentApp:
    return AgentApp(
        runtime=Runtime.development(agents=[strict], verifiers=[polite]), agents=[strict]
    )


def build_unenforced() -> AgentApp:
    return AgentApp(
        runtime=Runtime.development(agents=[strict], verifiers=[polite], enforce=False),
        agents=[strict],
    )
"""


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    yield from module_writer(tmp_path, monkeypatch)


def fail_on_block(app: str, agent: str, arguments: str, *extra: str) -> int:
    return main(
        ["run", "--app", app, "--agent", agent, "--input", arguments, "--run-id", "f1", *extra]
    )


def test_fail_on_block_exits_three_when_the_release_is_blocked(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(POLICY_APP, "policy")
    assert fail_on_block(f"{name}:build", "strict", '{"text": "x"}', "--fail-on-block") == 3
    captured = capsys.readouterr()
    assert "decision: block" in captured.out
    assert captured.err.startswith("cli/run.py: run: strict (run f1): ")


def test_a_blocked_release_exits_zero_without_the_option(
    modules: ModuleWriter,
) -> None:
    name = modules.write(POLICY_APP, "policy")
    assert fail_on_block(f"{name}:build", "strict", '{"text": "x"}') == 0


def test_fail_on_block_exits_zero_when_the_release_is_released(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert fail_on_block(f"{name}:build", "chat", '{"message": "hi"}', "--fail-on-block") == 0
    assert capsys.readouterr().err == ""


def test_fail_on_block_ignores_agents_that_return_plain_values(modules: ModuleWriter) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert fail_on_block(f"{name}:build", "plain", '{"n": 1}', "--fail-on-block") == 0


def test_fail_on_block_warns_about_an_unenforced_release(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(POLICY_APP, "policy")
    code = fail_on_block(f"{name}:build_unenforced", "strict", '{"text": "x"}', "--fail-on-block")
    captured = capsys.readouterr()
    assert code == 0
    assert "unenforced: block" in captured.out.splitlines()
    assert captured.err.startswith("warning: cli/run.py: run: strict (run f1): ")
    assert "block" in captured.err


def test_an_unenforced_release_is_silent_on_stderr_without_the_option(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(POLICY_APP, "policy")
    assert fail_on_block(f"{name}:build_unenforced", "strict", '{"text": "x"}') == 0
    assert capsys.readouterr().err == ""


def json_fail_on_block(
    monkeypatch: pytest.MonkeyPatch, app: str, agent: str, arguments: dict[str, object]
) -> int:
    request = json.dumps({"agent": agent, "input": arguments})
    monkeypatch.setattr(sys, "stdin", io.StringIO(request))
    return main(["run", "--app", app, "--json", "--run-id", "f1", "--fail-on-block"])


def test_fail_on_block_with_json_exits_three_after_the_response(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(POLICY_APP, "policy")
    assert json_fail_on_block(monkeypatch, f"{name}:build", "strict", {"text": "x"}) == 3
    captured = capsys.readouterr()
    response = json.loads(captured.out)
    assert response["status"] == "ok" and response["outcome"] == "block"
    assert captured.err == "cli/run.py: run: strict (run f1): the release decision is block\n"


@pytest.mark.parametrize(
    ("app", "build", "agent", "arguments"),
    [
        (CHAT_APP, "build", "chat", {"message": "hi"}),
        (CHAT_APP, "build", "plain", {"n": 1}),
        (POLICY_APP, "build_unenforced", "strict", {"text": "x"}),
    ],
)
def test_fail_on_block_with_json_exits_zero_unless_the_release_is_blocked(
    modules: ModuleWriter,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    app: str,
    build: str,
    agent: str,
    arguments: dict[str, object],
) -> None:
    name = modules.write(app, f"json_{build}_{agent}")
    assert json_fail_on_block(monkeypatch, f"{name}:{build}", agent, arguments) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"


@pytest.mark.parametrize(
    ("extra", "options"),
    [
        (["--agent", "strict"], "--agent"),
        (["--input", "{}"], "--input"),
        (["--agent", "strict", "--input", "{}"], "--agent and --input"),
    ],
)
def test_run_json_refuses_agent_and_input_options(
    modules: ModuleWriter,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    options: str,
) -> None:
    name = modules.write(POLICY_APP, "policy")
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"agent": "strict", "input": {"text": "x"}}'))
    assert main(["run", "--app", f"{name}:build", "--json", *extra]) == 2
    response = json.loads(capsys.readouterr().out)
    assert response["status"] == "error"
    assert response["message"] == (
        f"cli/run.py: run: {options}: cannot be used with --json; "
        "the agent and its input are read from standard input"
    )


def report(
    posture: SecurityPosture, *states: tuple[Protection, ProtectionStatus]
) -> SecurityReport:
    return SecurityReport(
        posture,
        tuple(
            ProtectionState(protection, status, f"{protection} detail")
            for protection, status in states
        ),
        None,
        None,
        False,
    )


def force_report(monkeypatch: pytest.MonkeyPatch, value: SecurityReport) -> None:
    monkeypatch.setattr(Runtime, "security_report", lambda self: value)


def test_check_prints_the_development_report(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert main(["check", "--app", f"{name}:build"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "posture: development"
    assert out[1] == "weakened: yes"
    assert "protections needing attention:" in out
    assert "  policy_bundle: DISABLED: static policy layers are used without a policy bundle" in out
    assert any(line.startswith("  audit: NOT_DECLARED: ") for line in out)
    assert out[-1] == "result: ok"


def test_forbid_development_exits_four(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert main(["check", "--app", f"{name}:build", "--forbid-development"]) == 4
    captured = capsys.readouterr()
    assert "result: fail" in captured.out
    assert captured.err == (
        "cli/inspection.py: check: runtime posture is development, which is forbidden\n"
    )


def test_forbid_development_passes_a_secure_runtime(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    force_report(
        monkeypatch, report(SecurityPosture.SECURE, (Protection.AUDIT, ProtectionStatus.ACTIVE))
    )
    assert main(["check", "--app", f"{name}:build", "--forbid-development"]) == 0
    out = capsys.readouterr().out
    assert "posture: secure" in out
    assert "weakened: no" in out
    assert "protections needing attention: none" in out


def test_posture_secure_lists_what_a_development_runtime_lacks(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert main(["check", "--app", f"{name}:build", "--posture", "secure"]) == 4
    captured = capsys.readouterr()
    assert "required posture: secure" in captured.out
    assert captured.err.startswith(
        "cli/inspection.py: check: --posture secure: the runtime posture is development; "
        "protections missing for secure: "
    )


def test_posture_secure_passes_a_secure_runtime_without_weakening(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = modules.write(CHAT_APP, "chat")
    force_report(
        monkeypatch,
        report(
            SecurityPosture.SECURE,
            (Protection.AUDIT, ProtectionStatus.ACTIVE),
            (Protection.APPROVAL, ProtectionStatus.NOT_DECLARED),
        ),
    )
    assert main(["check", "--app", f"{name}:build", "--posture", "secure"]) == 0


def test_posture_secure_fails_a_weakened_secure_runtime(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    force_report(
        monkeypatch,
        report(SecurityPosture.SECURE, (Protection.AUDIT, ProtectionStatus.DISABLED)),
    )
    assert main(["check", "--app", f"{name}:build", "--posture", "secure"]) == 4
    assert capsys.readouterr().err == (
        "cli/inspection.py: check: --posture secure: weakened protections: audit\n"
    )


def test_posture_takes_only_secure_since_development_would_check_nothing(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert main(["check", "--app", f"{name}:build", "--posture", "development"]) == 2
    assert "invalid choice: 'development'" in capsys.readouterr().err


def test_check_writes_json(modules: ModuleWriter, capsys: pytest.CaptureFixture[str]) -> None:
    name = modules.write(CHAT_APP, "chat")
    code = main(["check", "--app", f"{name}:build", "--format", "json", "--forbid-development"])
    record = json.loads(capsys.readouterr().out)
    assert code == 4
    assert record["posture"] == "development"
    assert record["weakened"] is True
    assert record["ok"] is False
    assert record["required_posture"] is None
    assert record["problems"]
    assert {entry["status"] for entry in record["protections"]} <= {"disabled", "not_declared"}


def test_check_reports_an_app_that_does_not_load(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "--app", "no_such_check_module:build"]) == 1
    assert capsys.readouterr().err.startswith("devtools/")


def test_check_rejects_a_malformed_app_reference(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "--app", "nocolon"]) == 2
    assert "--app" in capsys.readouterr().err


def test_check_rejects_an_unknown_posture(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "--app", "m:f", "--posture", "paranoid"]) == 2
    assert "invalid choice" in capsys.readouterr().err


def test_check_requires_an_app(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check"]) == 2
    assert "--app" in capsys.readouterr().err


GLOBAL_KEY_APP = """
from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import Context, Runtime, agent, register


@register("payments", "charge", key="order_id", key_scope="global")
async def charge(order_id: str) -> str:
    return order_id


@register("notes", "save", key="note_id", key_scope="run")
async def save(note_id: str) -> str:
    return note_id


@agent
async def pay(ctx: Context, order_id: str) -> str:
    return await ctx.tool(charge, order_id)


def build() -> AgentApp:
    return AgentApp(
        runtime=Runtime.development(agents=[pay], registered=[charge, save]), agents=[pay]
    )


def build_run_scoped() -> AgentApp:
    return AgentApp(runtime=Runtime.development(agents=[pay], registered=[save]), agents=[pay])
"""


def test_check_warns_about_a_global_key_on_the_in_memory_journal(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(GLOBAL_KEY_APP, "global_key")
    assert main(["check", "--app", f"{name}:build"]) == 0
    captured = capsys.readouterr()
    out = captured.out.splitlines()
    warning = out[out.index("warnings:") + 1]
    assert warning.startswith("  devtools/checks.py: journal: the effect journal is in memory")
    assert "payments.charge" in warning and "notes.save" not in warning
    assert out[-1] == "result: ok"
    assert captured.err.startswith("warning: devtools/checks.py: journal: ")
    assert main(["check", "--app", f"{name}:build", "--format", "json"]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["ok"] is True and record["problems"] == []
    assert len(record["warnings"]) == 1


def test_check_has_no_journal_warning_without_a_global_key(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(GLOBAL_KEY_APP, "global_key")
    assert main(["check", "--app", f"{name}:build_run_scoped"]) == 0
    captured = capsys.readouterr()
    assert "warnings:" not in captured.out
    assert captured.err == ""
    assert main(["check", "--app", f"{name}:build_run_scoped", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["warnings"] == []


def test_a_static_check_says_it_did_not_contact_the_stores(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    force_report(
        monkeypatch, report(SecurityPosture.SECURE, (Protection.AUDIT, ProtectionStatus.ACTIVE))
    )
    assert main(["check", "--app", f"{name}:build", "--posture", "secure"]) == 0
    assert "not contacted (add --live" in capsys.readouterr().err


def test_live_check_reports_ready(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert main(["check", "--app", f"{name}:build", "--live"]) == 0
    assert "live: ready" in capsys.readouterr().err


def test_live_check_exits_five_when_the_journal_cannot_be_read(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")

    def unreachable(self: object) -> tuple[str, ...]:
        raise ConnectionRefusedError("journal host unreachable")

    monkeypatch.setattr(ClosedEffectJournal, "unfinished", unreachable)
    assert main(["check", "--app", f"{name}:build", "--live"]) == 5
    err = capsys.readouterr().err
    assert "live: journal_unavailable:ConnectionRefusedError" in err
    assert "live: not ready" in err
    assert "unreachable" not in err.replace("journal host", "")


UNAWAITED_APP = """
from typing import Any

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import Context, ReleaseResult, Runtime, agent


@agent()
async def forgetful(ctx: Context, text: str) -> ReleaseResult:
    ctx.release({"text": text})
    return await ctx.release({"text": text})


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(agents=[forgetful]), agents=[forgetful])
"""


def test_check_static_reports_each_agent(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(CHAT_APP, "chat")
    assert main(["check", "--app", f"{name}:build", "--static"]) == 0
    out = capsys.readouterr().out
    assert "static analysis (advice for development" in out
    assert "  chat: " in out


def test_check_static_fails_on_a_definite_violation(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(UNAWAITED_APP, "unawaited")
    assert main(["check", "--app", f"{name}:build", "--static"]) == 4
    out = capsys.readouterr().out
    assert "  forgetful: error" in out
    assert "not_awaited" in out


def test_check_static_violation_is_not_checked_without_the_option(
    modules: ModuleWriter,
) -> None:
    name = modules.write(UNAWAITED_APP, "unawaited")
    assert main(["check", "--app", f"{name}:build"]) == 0


def test_check_static_writes_json(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(UNAWAITED_APP, "unawaited")
    assert main(["check", "--app", f"{name}:build", "--static", "--format", "json"]) == 4
    record = json.loads(capsys.readouterr().out)
    (agent,) = record["static"]
    assert agent["agent"] == "forgetful"
    assert agent["overall"] == "error"
    assert {"error"} <= {finding["outcome"] for finding in agent["findings"]}
    assert "static" not in json.loads(_json_without_static(modules, capsys))


def _json_without_static(modules: ModuleWriter, capsys: pytest.CaptureFixture[str]) -> str:
    name = modules.write(CHAT_APP, "chat")
    main(["check", "--app", f"{name}:build", "--format", "json"])
    return capsys.readouterr().out
