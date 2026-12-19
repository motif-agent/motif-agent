import io
import json
import re
import runpy
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from devtools_support import CHAT_APP, ModuleWriter, module_writer
from golden import assert_golden
from tystio.agent.cli import _viewer as cli_viewer
from tystio.agent.cli import run as cli
from tystio.agent.cli.commands import main
from tystio.agent.ext.audit.jsonl import JsonlAuditSink
from tystio.agent.kernel.release import ReleaseDecision, ReleaseResult
from tystio.agent.platform.ids import CountingIds, ids_from
from tystio.agent.sdk import Protection, Runtime, SecurityPosture
from tystio.viewer.schema import validate_manifest, validate_run_response
from tystio.viewer.server import RunCommand


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    yield from module_writer(tmp_path, monkeypatch)


@pytest.fixture
def chat_app(modules: ModuleWriter) -> str:
    return modules.write(CHAT_APP, "chat")


@pytest.fixture
def audit_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("DEVTOOLS_AUDIT", str(path))
    return path


RECORDING_APP = """
import os
from datetime import timedelta
from typing import Any

from tystio.agent.kernel.labels import Destination, SecurityLabel
from tystio.agent.devtools.app import AgentApp
from tystio.agent.ext.replay.recording import FileRecordVault, Recorder, RecordingLedger
from tystio.agent.sdk import (
    MODEL_ACTION,
    AssuranceRegistry,
    Context,
    OperationKind,
    PolicyLayer,
    ReleaseResult,
    Runtime,
    SecurityConfig,
    agent,
    json_adapter,
    wall_clock,
)

MODEL = "chat-model"
ROUTE = (OperationKind.MODEL_CALL, MODEL, MODEL_ACTION)


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


@agent
async def chat(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.invoke(OperationKind.MODEL_CALL, MODEL, MODEL_ACTION, {"message": message})
    return await ctx.release({"answer": reply["text"]})


@agent
async def tolerant(ctx: Context, message: str) -> dict[str, Any]:
    try:
        await ctx.invoke(OperationKind.MODEL_CALL, MODEL, MODEL_ACTION, {"message": message})
    except Exception as error:
        return {"swallowed": type(error).__name__}
    return {"swallowed": None}


def _runtime(adapter: Any, **extra: Any) -> Runtime:
    return Runtime.local(
        registry=AssuranceRegistry(),
        verifiers=[],
        policy_layers=[PolicyLayer("development")],
        security=SecurityConfig.development(),
        adapters={ROUTE: adapter},
        **extra,
    )


def live() -> AgentApp:
    return AgentApp(runtime=_runtime(json_adapter(echo_model)), agents=[chat, tolerant])


def recording() -> AgentApp:
    vault = FileRecordVault(
        os.environ["DEVTOOLS_RECORDINGS"], wall_clock, timedelta(days=1), frozenset({"replay"})
    )
    recorder = Recorder(vault, RecordingLedger(), wall_clock, label="chat")
    runtime = _runtime(recorder.wrap(json_adapter(echo_model)))
    return AgentApp(runtime=runtime, agents=[chat, tolerant])


def labelled() -> AgentApp:
    runtime = _runtime(
        json_adapter(echo_model),
        source_labels={ROUTE: SecurityLabel()},
        destinations={"out": Destination("out", SecurityLabel())},
    )
    return AgentApp(runtime=runtime, agents=[chat])
"""

WITHHELD_APP = """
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
    return VerificationResult(Verdict.FAIL, (Diagnostic("too_rude"), Diagnostic("too_loud")))


@agent(requires=[TONE])
async def strict(ctx: Context, text: str) -> ReleaseResult:
    await ctx.verify(TONE, {"text": text})
    return await ctx.release({"text": text})


def build() -> AgentApp:
    return AgentApp(
        runtime=Runtime.development(agents=[strict], verifiers=[polite]), agents=[strict]
    )
"""


def run_chat(app: str, run_id: str, *extra: str) -> int:
    return main(
        ["run", "--app", app, "--agent", "chat", "--input", '{"message": "hi"}']
        + ["--run-id", run_id, *extra]
    )


def test_help_names_every_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: tystio-agent")
    for command in ("manifest", "trace", "run", "dev"):
        assert command in out


@pytest.mark.parametrize("command", ["manifest", "trace", "run", "dev"])
def test_each_command_has_help(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([command, "--help"]) == 0
    assert capsys.readouterr().out.startswith(f"usage: tystio-agent {command}")


def test_a_missing_command_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert "required: command" in capsys.readouterr().err


def test_a_missing_required_option_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["manifest"]) == 2
    assert "--app" in capsys.readouterr().err


def test_an_unknown_trace_format_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["trace", "--audit", "a", "--run", "r", "--format", "dot"]) == 2
    assert "invalid choice: 'dot'" in capsys.readouterr().err


def test_the_module_entry_point_prints_usage() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "tystio.agent.cli", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout.startswith("usage: tystio-agent")


def test_the_module_entry_point_exits_with_the_cli_status(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["tystio-agent", "trace"])
    monkeypatch.delitem(sys.modules, "tystio.agent.devtools.__main__", raising=False)
    with pytest.raises(SystemExit) as exit_request:
        runpy.run_module("tystio.agent.cli", run_name="__main__")
    assert exit_request.value.code == 2
    assert "--run is required" in capsys.readouterr().err


def test_manifest_writes_json_to_standard_output(
    chat_app: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["manifest", "--app", f"{chat_app}:build"]) == 0
    manifest = json.loads(capsys.readouterr().out)
    validate_manifest(manifest)
    assert manifest["version"] == "v1"
    assert [entry["id"] for entry in manifest["agents"]] == ["chat", "explode", "plain"]
    assert {
        "from": f"{chat_app}.chat",
        "to": f"{chat_app}.draft",
        "certainty": "confirmed",
        "kinds": [],
    } in (manifest["edges"])


def test_manifest_writes_the_output_file(
    chat_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "manifest.json"
    assert main(["manifest", "--app", f"{chat_app}:build", "-o", str(output)]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"wrote the manifest to {output}\n"
    assert captured.err == ""
    manifest = json.loads(output.read_text(encoding="utf-8"))
    validate_manifest(manifest)
    assert output.read_text(encoding="utf-8").endswith("}\n")


def test_manifest_reports_an_unwritable_output(
    chat_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "missing-directory" / "manifest.json"
    assert main(["manifest", "--app", f"{chat_app}:build", "--output", str(output)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("cli/common.py: manifest: FileNotFoundError: ")
    assert not output.exists()


@pytest.mark.parametrize("reference", ["no_separator", ":build", "module:"])
def test_a_malformed_app_reference_is_a_usage_error(
    reference: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["manifest", "--app", reference]) == 2
    assert capsys.readouterr().err == (
        f"cli/common.py: --app: '{reference}' must be 'module:function' returning an AgentApp\n"
    )


def test_an_unimportable_app_module_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["manifest", "--app", "devtools_no_such_module:build"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("devtools/app.py: devtools_no_such_module:build: ")
    assert err.count("\n") == 1


def test_a_missing_factory_fails(chat_app: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["manifest", "--app", f"{chat_app}:nothing_here"]) == 1
    assert capsys.readouterr().err.startswith(f"devtools/app.py: {chat_app}:nothing_here: ")


def test_a_factory_that_is_not_callable_fails(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write("build = 3\n")
    assert main(["manifest", "--app", f"{name}:build"]) == 1
    assert capsys.readouterr().err == f"devtools/app.py: {name}:build: is not callable\n"


def test_a_factory_returning_something_else_fails(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write("def build():\n    return {'runtime': None}\n")
    assert main(["manifest", "--app", f"{name}:build"]) == 1
    assert capsys.readouterr().err == (
        f"devtools/app.py: {name}:build: returned dict, not AgentApp\n"
    )


def test_a_raising_factory_is_reported_with_its_type(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write("def build():\n    raise RuntimeError('boom')\n")
    assert main(["manifest", "--app", f"{name}:build"]) == 1
    assert capsys.readouterr().err == "cli/common.py: manifest: RuntimeError: boom\n"


def test_a_located_failure_message_is_printed_unchanged(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write("def build():\n    raise RuntimeError('my/app.py: settings: missing')\n")
    assert main(["manifest", "--app", f"{name}:build"]) == 1
    assert capsys.readouterr().err == "my/app.py: settings: missing\n"


def test_run_prints_the_release_result(chat_app: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_chat(f"{chat_app}:build", "try-fixed") == 0
    assert capsys.readouterr().out.splitlines() == [
        "decision: release",
        "reason: ok",
        'content: {"answer":"hello, hi"}',
        "run_id: try-fixed",
    ]


def test_run_prints_a_plain_result_as_json_with_a_generated_run_id(
    chat_app: str, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["run", "--app", f"{chat_app}:build", "--agent", "plain", "--input", '{"n": 4}']
    assert main(arguments) == 0
    out = capsys.readouterr().out
    body, _, last = out.rstrip("\n").rpartition("\n")
    assert json.loads(body) == {"n": 4, "doubled": 8}
    assert re.fullmatch(r"run_id: try-[0-9a-f]{12}", last)


def test_run_prints_withheld_decisions_and_diagnostics(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(WITHHELD_APP, "withheld")
    arguments = ["run", "--app", f"{name}:build", "--agent", "strict", "--input", '{"text": "x"}']
    assert main([*arguments, "--run-id", "w1"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "decision: block",
        "reason: failed:demo.tone",
        "diagnostic: too_rude",
        "diagnostic: too_loud",
        "run_id: w1",
    ]


def test_run_points_at_the_trace_command_when_the_app_has_an_audit_log(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "r-audit") == 0
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == (
        f"view the run: tystio-agent trace --audit {audit_file} --run r-audit"
    )
    assert audit_file.is_file()


def test_run_rejects_an_unknown_agent(chat_app: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", f"{chat_app}:build", "--agent", "nobody"]) == 2
    assert capsys.readouterr().err == (
        "cli/common.py: run: --agent: unknown agent 'nobody'; "
        "available: ['chat', 'explode', 'plain']\n"
    )


def test_run_refuses_an_app_whose_agents_share_a_name(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    twice = (
        CHAT_APP
        + """

def twice() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[plain, plain])
"""
    )
    name = modules.write(twice, "twice")
    assert main(["run", "--app", f"{name}:twice", "--agent", "plain", "--input", "{}"]) == 2
    assert capsys.readouterr().err == ("devtools/app.py: agents: duplicate agent name plain\n")


def test_run_rejects_invalid_json_input(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", "x:y", "--agent", "a", "--input", "{not json"]) == 2
    assert capsys.readouterr().err.startswith("cli/run.py: run: --input: invalid JSON: ")


def test_run_rejects_input_that_is_not_an_object(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", "x:y", "--agent", "a", "--input", "[1, 2]"]) == 2
    assert capsys.readouterr().err == (
        "cli/run.py: run: --input: must be a JSON object of arguments\n"
    )


def test_run_reports_an_agent_failure(chat_app: str, capsys: pytest.CaptureFixture[str]) -> None:
    arguments = ["run", "--app", f"{chat_app}:build", "--agent", "explode", "--run-id", "r9"]
    assert main(arguments) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "cli/run.py: run: explode (run r9): ValueError: kaboom\n"


def test_run_reports_arguments_the_agent_does_not_take(
    chat_app: str, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["run", "--app", f"{chat_app}:build", "--agent", "plain", "--input", '{"m": 1}']
    assert main([*arguments, "--run-id", "r8"]) == 1
    assert capsys.readouterr().err.startswith("cli/run.py: run: plain (run r8): TypeError: ")


def test_run_refuses_a_runtime_without_the_development_posture(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Runtime, "posture", property(lambda self: SecurityPosture.SECURE))
    assert run_chat(f"{chat_app}:build", "r1") == 1
    err = capsys.readouterr().err
    assert err.startswith("cli/common.py: run: refused; runtime posture is ")
    assert "only with the development posture" in err


@pytest.fixture
def recording_app(modules: ModuleWriter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("DEVTOOLS_RECORDINGS", str(tmp_path / "recordings"))
    return modules.write(RECORDING_APP, "recording")


def test_replay_answers_from_a_recording(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recordings = tmp_path / "recordings"
    assert run_chat(f"{recording_app}:recording", "record-1") == 0
    assert len(list(recordings.iterdir())) == 1
    capsys.readouterr()

    assert run_chat(f"{recording_app}:live", "replay-1", "--replay", str(recordings)) == 0
    assert capsys.readouterr().out.splitlines() == [
        "decision: release",
        "reason: ok",
        'content: {"answer":"hello, hi"}',
        "run_id: replay-1",
        f"replay: recording {recordings}, hits 1, misses 0",
    ]


def test_replay_refuses_a_recording_made_before_routes_were_stored(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recordings = tmp_path / "recordings"
    assert run_chat(f"{recording_app}:recording", "record-1") == 0
    (path,) = recordings.iterdir()
    document = json.loads(path.read_bytes())
    assert document["route"] == ["model_call", "chat-model", "complete"]
    for field in ("format", "route", "occurrence"):
        del document[field]
    path.write_bytes(json.dumps(document).encode())
    capsys.readouterr()

    assert run_chat(f"{recording_app}:live", "replay-1", "--replay", str(recordings)) == 1
    assert "cannot be read" in capsys.readouterr().err


def test_replay_needs_an_existing_directory(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nowhere"
    assert run_chat(f"{recording_app}:live", "r1", "--replay", str(missing)) == 2
    assert capsys.readouterr().err == (
        f"cli/run.py: run: --replay: {missing}: directory not found\n"
    )


def test_replay_from_an_empty_directory_fails_the_run(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run_chat(f"{recording_app}:live", "r2", "--replay", str(empty)) == 1
    err = capsys.readouterr().err
    assert err.startswith("cli/run.py: run: chat (run r2): ReplayMiss: ")
    assert "no recording for digest" in err


def test_replay_misses_swallowed_by_the_agent_still_fail(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    arguments = ["run", "--app", f"{recording_app}:live", "--agent", "tolerant"]
    arguments += ["--input", '{"message": "hi"}', "--run-id", "r3", "--replay", str(empty)]
    assert main(arguments) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        f"cli/run.py: run: --replay: tolerant (run r3): 1 of 1 calls had no recording in "
        f"{empty}; the run is not a replay\n"
    )


def test_replay_is_refused_when_labels_protect_the_routes(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{recording_app}:labelled", "r4", "--replay", str(tmp_path)) == 1
    assert capsys.readouterr().err == (
        "cli/run.py: run: --replay: sdk/execution/runtime.py: replay: refused; the runtime "
        "enforces information labels on adapter routes, which a replay would bypass\n"
    )


def test_replay_is_refused_when_approval_protects_the_routes(
    recording_app: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    report = SimpleNamespace(active=frozenset({Protection.APPROVAL}))
    monkeypatch.setattr(Runtime, "security_report", lambda self: report)
    assert run_chat(f"{recording_app}:live", "r5", "--replay", str(tmp_path)) == 1
    assert "the runtime enforces approval on adapter routes" in capsys.readouterr().err


def test_trace_rebuilds_a_run_written_by_the_run_command(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "traced") == 0
    capsys.readouterr()

    assert main(["trace", "--audit", str(audit_file), "--run", "traced"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    record = json.loads(captured.out)
    assert record["run_id"] == "traced"
    assert record["torn_tail"] is False
    assert record["invalid_lines"] == []
    [run] = record["spans"]
    assert (run["unit"], run["status"]) == ("run", "OK")
    [agent] = run["children"]
    assert agent["name"] == f"agent.invoke {chat_app}.chat"
    assert [event["name"] for event in agent["events"]] == ["release.decided"]
    [block] = agent["children"]
    assert block["name"] == f"agent.block {chat_app}.draft"
    [model_call] = block["children"]
    assert model_call["name"] == "agent.operation model_call:chat-model.complete"
    assert model_call["children"] == []


def test_trace_renders_mermaid(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "drawn") == 0
    capsys.readouterr()

    assert main(["trace", "--audit", str(audit_file), "--run", "drawn", "--format", "mermaid"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == ["flowchart TD", '  s0["run drawn [OK]"]']
    assert "release.decided: decision=release reason_code=ok" in lines[2]
    assert ["  s0 --> s1", "  s1 --> s2", "  s2 --> s3"] == lines[5:8]


@pytest.mark.parametrize(("output", "golden"), [("mermaid", "trace.mmd"), ("json", "trace.json")])
def test_trace_output_matches_the_golden_file(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str], output: str, golden: str
) -> None:
    with ids_from(CountingIds(prefix="id-")):
        assert run_chat(f"{chat_app}:audited", "golden") == 0
    capsys.readouterr()
    assert main(["trace", "--audit", str(audit_file), "--run", "golden", "--format", output]) == 0
    out = re.sub(r'"duration_ms": [0-9.]+', '"duration_ms": 0', capsys.readouterr().out)
    assert_golden(golden, out.replace(chat_app, "<app>"))


def test_trace_warns_about_unreadable_lines(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "torn") == 0
    capsys.readouterr()
    lines = audit_file.read_text(encoding="utf-8").splitlines(keepends=True)
    damaged = [lines[0], "this is not json\n", *lines[1:], '{"event_id": "half']
    audit_file.write_text("".join(damaged), encoding="utf-8")

    assert main(["trace", "--audit", str(audit_file), "--run", "torn"]) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        "warning: the audit log has unreadable lines (torn last line: True, invalid lines: [2]).\n"
    )
    record = json.loads(captured.out)
    assert record["torn_tail"] is True
    assert record["invalid_lines"] == [2]
    assert record["spans"]


def test_trace_reports_a_missing_audit_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "absent.jsonl"
    assert main(["trace", "--audit", str(missing), "--run", "r1"]) == 1
    assert capsys.readouterr().err.startswith(f"ext/audit/jsonl.py: read_audit_log: {missing}: ")


def test_trace_reports_a_log_without_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    garbage = tmp_path / "garbage.jsonl"
    garbage.write_text("not json\n[1, 2]\n", encoding="utf-8")
    assert main(["trace", "--audit", str(garbage), "--run", "r1"]) == 1
    assert capsys.readouterr().err == (
        f"cli/trace.py: trace: run 'r1' has no events in {garbage}\n"
    )


def test_trace_reports_a_run_that_is_not_in_the_log(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "present") == 0
    capsys.readouterr()
    assert main(["trace", "--audit", str(audit_file), "--run", "absent"]) == 1
    assert "run 'absent' has no events" in capsys.readouterr().err


def run_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    app: str,
    request: object,
    *extra: str,
) -> tuple[int, dict[str, object]]:
    text = request if isinstance(request, str) else json.dumps(request)
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))
    code = main(["run", "--app", app, "--json", *extra])
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    response = json.loads(out)
    validate_run_response(response)
    return code, response


def test_run_json_answers_with_the_release_result(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request = {"agent": "chat", "input": {"message": "hi"}}
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:build", request, "--run-id", "j1")
    assert code == 0
    assert response == {
        "run_id": "j1",
        "status": "ok",
        "outcome": "release",
        "reason": "ok",
        "output": {"answer": "hello, hi"},
        "diagnostics": [],
        "trace_id": None,
        "message": None,
    }


def test_run_json_answers_with_a_plain_result_and_a_generated_run_id(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request = {"agent": "plain", "input": {"n": 4}}
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:build", request)
    assert code == 0
    assert response["output"] == {"n": 4, "doubled": 8} and response["outcome"] is None
    assert re.fullmatch(r"try-[0-9a-f]{12}", str(response["run_id"]))


def test_run_json_carries_withheld_decisions_and_diagnostics(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(WITHHELD_APP, "withheld")
    request = {"agent": "strict", "input": {"text": "x"}}
    code, response = run_json(monkeypatch, capsys, f"{name}:build", request)
    assert code == 0
    assert response["outcome"] == "block" and response["reason"] == "failed:demo.tone"
    assert response["diagnostics"] == ["too_rude", "too_loud"]
    assert response["output"] is None


PRINTING_APP = """
from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import Context, Runtime, agent


@agent
async def chatty(ctx: Context) -> str:
    print("debug output from the agent")
    return "done"


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(), agents=[chatty])
"""


def test_run_json_keeps_what_the_agent_prints_off_the_response(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(PRINTING_APP, "printing")
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"agent": "chatty", "input": {}}'))
    assert main(["run", "--app", f"{name}:build", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["output"] == "done"
    assert "debug output from the agent" in captured.err


LOUD_IMPORT_APP = 'print("printed while the app module is imported")\n' + PRINTING_APP.replace(
    "    return AgentApp(", '    print("printed while the app is built")\n    return AgentApp('
)


def test_run_json_keeps_what_the_app_prints_on_import_off_the_response(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(LOUD_IMPORT_APP, "loud_import")
    request = {"agent": "chatty", "input": {}}
    code, response = run_json(monkeypatch, capsys, f"{name}:build", request)
    assert code == 0 and response["output"] == "done"


def test_run_json_keeps_import_output_off_an_error_response(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(LOUD_IMPORT_APP, "loud_failure")
    request = {"agent": "nobody", "input": {}}
    code, response = run_json(monkeypatch, capsys, f"{name}:build", request)
    assert code == 2 and response["status"] == "error"


def test_manifest_keeps_what_the_app_prints_on_import_off_standard_output(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(LOUD_IMPORT_APP, "loud_manifest")
    assert main(["manifest", "--app", f"{name}:build"]) == 0
    captured = capsys.readouterr()
    validate_manifest(json.loads(captured.out))
    assert "printed while the app module is imported" in captured.err
    assert "printed while the app is built" in captured.err


@pytest.mark.parametrize(
    ("request_text", "message"),
    [
        ("{not json", "cli/run.py: run: --json: invalid JSON: "),
        ('{"agent": "chat"}', "tystio/viewer/schema.py: run request: input must be a JSON object"),
        (
            '{"agent": "nobody", "input": {}}',
            "cli/common.py: run: --agent: unknown agent 'nobody'; ",
        ),
    ],
)
def test_run_json_answers_a_request_it_cannot_run_with_an_error(
    chat_app: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    request_text: str,
    message: str,
) -> None:
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:build", request_text)
    assert code == 2
    assert response["status"] == "error" and response["run_id"] is None
    assert str(response["message"]).startswith(message)


def test_run_json_reports_an_agent_failure_with_its_run_id(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request = {"agent": "explode", "input": {}}
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:build", request, "--run-id", "j9")
    assert code == 1
    assert response["status"] == "error" and response["run_id"] == "j9"
    assert response["message"] == "cli/run.py: run: explode (run j9): ValueError: kaboom"


def test_run_json_refuses_a_runtime_without_the_development_posture(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Runtime, "posture", property(lambda self: SecurityPosture.SECURE))
    request = {"agent": "chat", "input": {"message": "hi"}}
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:build", request)
    assert code == 1 and response["run_id"] is None
    assert str(response["message"]).startswith("cli/common.py: run: refused; runtime posture")


def test_run_json_reads_the_trace_id_from_the_audit_log(
    chat_app: str,
    audit_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen: list[str] = []

    def events(path: str, run_id: str) -> tuple[SimpleNamespace, ...]:
        seen.append(run_id)
        return (SimpleNamespace(trace_id=None), SimpleNamespace(trace_id="4bf92f35"))

    monkeypatch.setattr(cli, "events_for_run", events)
    request = {"agent": "chat", "input": {"message": "hi"}}
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:audited", request, "--run-id", "t1")
    assert code == 0 and response["trace_id"] == "4bf92f35" and seen == ["t1"]


def test_an_unreadable_audit_log_leaves_the_trace_id_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unreadable(path: str, run_id: str) -> tuple[object, ...]:
        raise OSError("gone")

    monkeypatch.setattr(cli, "events_for_run", unreadable)
    app = SimpleNamespace(audit_path="audit.jsonl")
    assert cli.trace_id(app, "r1") is None  # type: ignore[arg-type]
    assert cli.trace_id(app, None) is None  # type: ignore[arg-type]


def test_a_missing_audit_log_leaves_the_trace_id_empty(tmp_path: Path) -> None:
    app = SimpleNamespace(audit_path=tmp_path / "absent" / "audit.jsonl")
    assert cli.trace_id(app, "r1") is None  # type: ignore[arg-type]


def test_run_json_still_answers_when_the_audit_log_cannot_be_read(
    chat_app: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DEVTOOLS_AUDIT", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(JsonlAuditSink, "append", lambda self, event: None)
    monkeypatch.setattr(JsonlAuditSink, "append_many", lambda self, events: None)
    request = {"agent": "plain", "input": {"n": 2}}
    code, response = run_json(monkeypatch, capsys, f"{chat_app}:audited", request, "--run-id", "a1")
    assert not (tmp_path / "audit.jsonl").exists()
    assert code == 0
    assert response["status"] == "ok" and response["output"] == {"n": 2, "doubled": 4}
    assert response["run_id"] == "a1" and response["trace_id"] is None

    code, response = run_json(
        monkeypatch, capsys, f"{chat_app}:audited", {"agent": "explode", "input": {}}
    )
    assert code == 1
    assert response["status"] == "error" and response["trace_id"] is None
    assert str(response["message"]).endswith("ValueError: kaboom")


def test_an_unenforced_release_and_text_content_are_reported() -> None:
    result = ReleaseResult(
        ReleaseDecision.RELEASE, b"plain words", "unenforced", (), ReleaseDecision.BLOCK
    )
    response = cli.result_response(result, "u1", None)
    assert response["output"] == "plain words"
    assert response["message"] == "unenforced: block"


def test_run_without_json_still_needs_an_agent(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", "x:y"]) == 2
    assert capsys.readouterr().err == "cli/run.py: run: --agent: is required without --json\n"


class StoppedServer:
    server_port = 8123

    def __init__(self) -> None:
        self.closed = False

    def serve_forever(self) -> None:
        raise KeyboardInterrupt

    def server_close(self) -> None:
        self.closed = True


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    captured: dict[str, object] = {}

    def fake_make_server(
        source: object, host: str, port: int, allowed: object, runner: object
    ) -> StoppedServer:
        server = StoppedServer()
        captured.update(
            source=source, host=host, port=port, allowed=allowed, runner=runner, server=server
        )
        return server

    monkeypatch.setattr(cli_viewer, "make_server", fake_make_server)
    return captured


def test_dev_serves_the_viewer_with_a_run_endpoint(
    chat_app: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    served: dict[str, object],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["dev", "--app", f"{chat_app}:build", "--allow-host", "box.local"]) == 0
    out = capsys.readouterr().out
    runner = served["runner"]
    assert isinstance(runner, RunCommand)
    assert f"run=run&token={runner.token}" in out.splitlines()[0]
    assert out.splitlines()[0].startswith("agent viewer: http://127.0.0.1:8123/index.html?")
    assert runner.command[-4:] == ("run", "--app", f"{chat_app}:build", "--json")
    assert runner.timeout == 300.0
    assert served["allowed"] == ["box.local"]
    server = served["server"]
    assert isinstance(server, StoppedServer) and server.closed


def test_dev_hands_the_replay_directory_to_every_run(
    chat_app: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    served: dict[str, object],
) -> None:
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    arguments = ["dev", "--app", f"{chat_app}:build", "--replay", str(recordings)]
    assert main([*arguments, "--timeout", "5"]) == 0
    runner = served["runner"]
    assert isinstance(runner, RunCommand)
    assert runner.command[-2:] == ("--replay", str(recordings.resolve()))
    assert runner.timeout == 5.0
    assert f"replay: models and tools answer from {recordings.resolve()}" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--host", "0.0.0.0"], "cli/dev.py: dev: --host: 0.0.0.0: is not a loopback"),
        (["--timeout", "0"], "cli/dev.py: dev: --timeout: must be a positive finite number"),
        (["--timeout", "nan"], "cli/dev.py: dev: --timeout: must be a positive finite number"),
        (["--timeout", "inf"], "cli/dev.py: dev: --timeout: must be a positive finite number"),
        (["--port", "65536"], "cli/dev.py: dev: --port: 65536: must be 0 to 65535"),
        (["--port", "-1"], "cli/dev.py: dev: --port: -1: must be 0 to 65535"),
        (["--replay", "missing-dir"], "cli/dev.py: dev: --replay: missing-dir: directory"),
    ],
)
def test_dev_rejects_unsafe_or_unusable_options(
    chat_app: str,
    capsys: pytest.CaptureFixture[str],
    served: dict[str, object],
    extra: list[str],
    message: str,
) -> None:
    assert main(["dev", "--app", f"{chat_app}:build", *extra]) == 2
    assert capsys.readouterr().err.startswith(message)
    assert not served


def test_dev_refuses_a_runtime_without_the_development_posture(
    chat_app: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    served: dict[str, object],
) -> None:
    monkeypatch.setattr(Runtime, "posture", property(lambda self: SecurityPosture.SECURE))
    assert main(["dev", "--app", f"{chat_app}:build"]) == 1
    assert capsys.readouterr().err.startswith("cli/common.py: dev: refused; runtime posture")
    assert not served


def test_dev_reports_a_port_it_cannot_bind(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise OSError(98, "Address already in use")

    monkeypatch.setattr(cli_viewer, "make_server", refuse)
    assert main(["dev", "--app", f"{chat_app}:build", "--port", "1"]) == 1
    assert capsys.readouterr().err == ("cli/dev.py: dev: 127.0.0.1:1: Address already in use\n")


def test_dev_commands_build_the_manifest_and_run_agents_in_subprocesses(
    chat_app: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    served: dict[str, object],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["dev", "--app", f"{chat_app}:build"]) == 0
    source, runner = served["source"], served["runner"]
    assert isinstance(runner, RunCommand)
    status, body = source.current()  # type: ignore[attr-defined]
    assert status == 200
    agents = {agent["id"]: agent for agent in json.loads(body)["agents"]}
    assert agents["plain"]["inputs"] == [{"name": "n", "annotation": "int", "default": None}]
    status, body = runner.run({"agent": "plain", "input": {"n": 4}})
    assert status == 200
    response = json.loads(body)
    assert response["status"] == "ok" and response["output"] == {"n": 4, "doubled": 8}


PACK_MODULE = """
from tystio.agent import Pack

pack = Pack("ko", group="language", languages=["ko"], license="Apache-2.0")
wrong = Pack("zh", group="language")
"""

NEEDS_EXTRA_MODULE = """
import tystio_test_absent_dependency
"""

BROKEN_MODULE = """
import tystio.agent.tystio_test_absent_module
"""


def test_pack_list_shows_installed_packs_and_loads_them_only_when_asked(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from importlib.metadata import EntryPoint

    from tystio.agent.app import pack as pack_module

    name = modules.write(PACK_MODULE, "pack")
    points = (
        EntryPoint("ko", f"{name}:pack", "tystio.packs"),
        EntryPoint("ja", f"{name}:wrong", "tystio.packs"),
    )
    monkeypatch.setattr(pack_module, "entry_points", lambda group: points)

    assert main(["pack", "list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"ja  {name}:wrong  (unknown)",
        f"ko  {name}:pack  (unknown)",
    ]
    assert main(["pack", "list", "--load", "--format", "json"]) == 1
    ja, ko = json.loads(capsys.readouterr().out)
    assert (ko["group"], ko["languages"]) == ("language", ["ko"])
    assert "is the pack 'zh', not the one its entry point names" in ja["error"]


def test_pack_list_reports_a_missing_extra_without_failing(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from importlib.metadata import EntryPoint

    from tystio.agent.app import pack as pack_module

    extra = modules.write(NEEDS_EXTRA_MODULE, "extra")
    broken = modules.write(BROKEN_MODULE, "broken")
    points = (EntryPoint("pdf", f"{extra}:pack", "tystio.packs"),)
    monkeypatch.setattr(pack_module, "entry_points", lambda group: points)
    assert main(["pack", "list", "--load", "--format", "json"]) == 0
    [pdf] = json.loads(capsys.readouterr().out)
    assert "tystio_test_absent_dependency" in pdf["missing"] and "error" not in pdf
    assert main(["pack", "list", "--load"]) == 0
    assert "NEEDS EXTRA" in capsys.readouterr().out

    points = (EntryPoint("ko", f"{broken}:pack", "tystio.packs"),)
    monkeypatch.setattr(pack_module, "entry_points", lambda group: points)
    assert main(["pack", "list", "--load", "--format", "json"]) == 1
    [ko] = json.loads(capsys.readouterr().out)
    assert "tystio.agent.tystio_test_absent_module" in ko["error"]


def test_pack_list_without_packs_says_how_to_install_them(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tystio.agent.app import pack as pack_module

    monkeypatch.setattr(pack_module, "entry_points", lambda group: ())
    assert main(["pack", "list"]) == 0
    assert capsys.readouterr().out == (
        "no packs installed; install the packs you use as extras of the core, "
        "such as pip install 'tystio-agent[ko,pdf]' or 'tystio-agent[all]'\n"
    )


TYPED_APP = """
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum

from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import Context, Runtime, agent


class Status(Enum):
    OK = "ok"


@dataclass(frozen=True)
class Item:
    amount: Decimal


@agent
async def typed(ctx: Context) -> dict[str, object]:
    return {
        "at": datetime(2026, 12, 9, 14, 0),
        "status": Status.OK,
        "item": Item(Decimal("1.50")),
    }


def build() -> AgentApp:
    return AgentApp(runtime=Runtime.development(agents=[typed]), agents=[typed])
"""


def test_run_json_writes_dates_enums_and_dataclasses_in_their_json_form(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(TYPED_APP, "typed")
    code, response = run_json(monkeypatch, capsys, f"{name}:build", {"agent": "typed", "input": {}})
    assert code == 0
    assert response["output"] == {
        "at": "2026-12-09T14:00:00",
        "status": "ok",
        "item": {"amount": "1.50"},
    }


NUMBERS_APP = """
from tystio.agent.devtools.app import AgentApp
from tystio.agent.sdk import Context, Runtime, agent


@agent
async def endless(ctx: Context) -> dict[str, object]:
    return {"score": float("nan"), "limit": float("inf")}


@agent
async def measured(ctx: Context) -> dict[str, object]:
    return {"score": 0.5}


def build() -> AgentApp:
    agents = [endless, measured]
    return AgentApp(runtime=Runtime.development(agents=agents), agents=agents)
"""
NOT_JSON = "cli/common.py: output: holds NaN or Infinity, which JSON cannot carry"


def test_run_json_reports_a_result_that_json_cannot_carry(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(NUMBERS_APP, "numbers")
    request = {"agent": "endless", "input": {}}
    code, response = run_json(monkeypatch, capsys, f"{name}:build", request, "--run-id", "n1")
    assert code == 1
    assert response["status"] == "error" and response["output"] is None
    assert response["run_id"] == "n1"
    assert str(response["message"]).startswith(NOT_JSON)

    code, response = run_json(
        monkeypatch, capsys, f"{name}:build", {"agent": "measured", "input": {}}
    )
    assert code == 0 and response["output"] == {"score": 0.5}


def test_run_reports_a_result_that_json_cannot_carry(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(NUMBERS_APP, "numbers")
    assert main(["run", "--app", f"{name}:build", "--agent", "endless"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(NOT_JSON)
    assert main(["run", "--app", f"{name}:build", "--agent", "measured", "--run-id", "m1"]) == 0
    assert capsys.readouterr().out == '{\n  "score": 0.5\n}\nrun_id: m1\n'


PROVIDER_APP = """
import os
from datetime import timedelta
from typing import Any

import httpx2

from tystio.agent.bridge.transport import MediatedHttp
from tystio.agent.devtools.app import AgentApp
from tystio.agent.ext.replay.recording import FileRecordVault, Recorder, RecordingLedger
from tystio.agent.sdk import Context, Runtime, agent, wall_clock

API = "https://api.example.test"


def answering(request: httpx2.Request) -> httpx2.Response:
    title = (b"x-title", b"caf\\xc3\\xa9")
    return httpx2.Response(200, content=b'{"text": "hello"}', headers=[title])


def unreachable(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError("a replayed run must not reach the upstream")


def _seam(upstream: Any) -> MediatedHttp:
    return MediatedHttp(
        "llm", origins=[API], kind="model", transport=httpx2.MockTransport(upstream)
    )


def app(seam: MediatedHttp, provider: Any) -> AgentApp:
    @agent
    async def ask(ctx: Context) -> dict[str, Any]:
        async with seam.client(ctx) as client:
            first = await client.post(f"{API}/v1/messages", content=b'{"q": "hi"}')
            second = await client.post(f"{API}/v1/messages", content=b'{"q": "hi"}')
        return {"titles": [first.headers["x-title"], second.headers["x-title"]]}

    return AgentApp(runtime=Runtime.development(providers=[provider], agents=[ask]), agents=[ask])


class Recorded:
    def __init__(self, seam: MediatedHttp) -> None:
        vault = FileRecordVault(
            os.environ["DEVTOOLS_RECORDINGS"], wall_clock, timedelta(days=1), frozenset({"replay"})
        )
        recorder = Recorder(vault, RecordingLedger(), wall_clock, label="ask")
        self.route = seam.route
        self.adapter = recorder.wrap(seam.adapter)


def recording() -> AgentApp:
    seam = _seam(answering)
    return app(seam, Recorded(seam))


def live() -> AgentApp:
    seam = _seam(unreachable)
    return app(seam, seam)
"""


def test_replay_answers_the_calls_of_an_http_provider(
    modules: ModuleWriter,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    recordings = tmp_path / "recordings"
    monkeypatch.setenv("DEVTOOLS_RECORDINGS", str(recordings))
    name = modules.write(PROVIDER_APP, "provider")
    assert main(["run", "--app", f"{name}:recording", "--agent", "ask", "--run-id", "p1"]) == 0
    assert len(list(recordings.iterdir())) == 2
    capsys.readouterr()

    code = main(
        [
            "run",
            "--app",
            f"{name}:live",
            "--agent",
            "ask",
            "--run-id",
            "p2",
            "--replay",
            str(recordings),
        ]
    )
    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "{",
        '  "titles": [',
        '    "caf\u00e9",',
        '    "caf\u00e9"',
        "  ]",
        "}",
        "run_id: p2",
        f"replay: recording {recordings}, hits 2, misses 0",
    ]


def test_version_names_the_installed_distribution(capsys: pytest.CaptureFixture[str]) -> None:
    from importlib.metadata import version

    assert main(["--version"]) == 0
    assert capsys.readouterr().out == f"tystio-agent {version('tystio-agent')}\n"


def test_pack_list_fails_when_two_distributions_declare_one_pack_name(
    modules: ModuleWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from importlib.metadata import EntryPoint

    from tystio.agent.app import pack as pack_module

    name = modules.write(PACK_MODULE, "pack")
    points = (
        EntryPoint("ko", f"{name}:pack", "tystio.packs"),
        EntryPoint("ko", f"{name}:other", "tystio.packs"),
        EntryPoint("ja", f"{name}:pack", "tystio.packs"),
    )
    monkeypatch.setattr(pack_module, "entry_points", lambda group: points)

    assert main(["pack", "list", "--format", "json"]) == 1
    ja, *shared = json.loads(capsys.readouterr().out)
    assert "error" not in ja
    assert [record["name"] for record in shared] == ["ko", "ko"]
    assert all("2 installed distributions declare the pack 'ko'" in r["error"] for r in shared)
