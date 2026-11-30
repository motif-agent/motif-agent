import json
import re
import runpy
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from motif.viewer.schema import validate_manifest

from devtools_support import CHAT_APP, ModuleWriter, module_writer
from motif.agent.devtools.cli import AUDIT_DEPRECATION, main
from motif.agent.sdk import Protection, Runtime, SecurityPosture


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

from motif.agent.core.labels import Destination, SecurityLabel
from motif.agent.devtools import AgentApp
from motif.agent.ext.replay import FileRecordVault, Recorder, RecordingLedger
from motif.agent.sdk import (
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

from motif.agent.devtools import AgentApp
from motif.agent.sdk import (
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


# --- parsing and help -----------------------------------------------------------------------


def test_help_names_every_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: motif-agent")
    for command in ("manifest", "trace", "run"):
        assert command in out


@pytest.mark.parametrize("command", ["manifest", "trace", "run"])
def test_each_command_has_help(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([command, "--help"]) == 0
    assert capsys.readouterr().out.startswith(f"usage: motif-agent {command}")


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
        [sys.executable, "-m", "motif.agent.devtools", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout.startswith("usage: motif-agent")


def test_the_module_entry_point_exits_with_the_cli_status(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["motif-agent", "trace"])
    monkeypatch.delitem(sys.modules, "motif.agent.devtools.__main__", raising=False)
    with pytest.raises(SystemExit) as exit_request:
        runpy.run_module("motif.agent.devtools", run_name="__main__")
    assert exit_request.value.code == 2
    assert "--audit" in capsys.readouterr().err


# --- manifest -------------------------------------------------------------------------------


def test_manifest_writes_json_to_standard_output(
    chat_app: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["manifest", "--app", f"{chat_app}:build"]) == 0
    manifest = json.loads(capsys.readouterr().out)
    validate_manifest(manifest)
    assert manifest["version"] == "v1"
    assert [entry["id"] for entry in manifest["agents"]] == ["chat", "explode", "plain"]
    assert {"from": f"{chat_app}.chat", "to": f"{chat_app}.draft", "certainty": "confirmed"} in (
        manifest["edges"]
    )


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
    assert err.startswith("devtools/cli.py: manifest: FileNotFoundError: ")
    assert not output.exists()


@pytest.mark.parametrize("reference", ["no_separator", ":build", "module:"])
def test_a_malformed_app_reference_is_a_usage_error(
    reference: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["manifest", "--app", reference]) == 2
    assert capsys.readouterr().err == (
        f"devtools/cli.py: --app: '{reference}' must be 'module:function' returning an AgentApp\n"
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
    assert capsys.readouterr().err == "devtools/cli.py: manifest: RuntimeError: boom\n"


def test_a_located_failure_message_is_printed_unchanged(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write("def build():\n    raise RuntimeError('my/app.py: settings: missing')\n")
    assert main(["manifest", "--app", f"{name}:build"]) == 1
    assert capsys.readouterr().err == "my/app.py: settings: missing\n"


# --- run ------------------------------------------------------------------------------------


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
        f"view the run: motif-agent trace --audit {audit_file} --run r-audit"
    )
    assert audit_file.is_file()


def test_run_rejects_an_unknown_agent(chat_app: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", f"{chat_app}:build", "--agent", "nobody"]) == 2
    assert capsys.readouterr().err == (
        "devtools/cli.py: run: --agent: unknown agent 'nobody'; "
        "available: ['chat', 'explode', 'plain']\n"
    )


def test_run_rejects_invalid_json_input(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", "x:y", "--agent", "a", "--input", "{not json"]) == 2
    assert capsys.readouterr().err.startswith("devtools/cli.py: run: --input: invalid JSON: ")


def test_run_rejects_input_that_is_not_an_object(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--app", "x:y", "--agent", "a", "--input", "[1, 2]"]) == 2
    assert capsys.readouterr().err == (
        "devtools/cli.py: run: --input: must be a JSON object of arguments\n"
    )


def test_run_reports_an_agent_failure(chat_app: str, capsys: pytest.CaptureFixture[str]) -> None:
    arguments = ["run", "--app", f"{chat_app}:build", "--agent", "explode", "--run-id", "r9"]
    assert main(arguments) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "devtools/cli.py: run: explode (run r9): ValueError: kaboom\n"


def test_run_reports_arguments_the_agent_does_not_take(
    chat_app: str, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["run", "--app", f"{chat_app}:build", "--agent", "plain", "--input", '{"m": 1}']
    assert main([*arguments, "--run-id", "r8"]) == 1
    assert capsys.readouterr().err.startswith("devtools/cli.py: run: plain (run r8): TypeError: ")


def test_run_refuses_a_runtime_without_the_development_posture(
    chat_app: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Runtime, "posture", property(lambda self: SecurityPosture.SECURE))
    assert run_chat(f"{chat_app}:build", "r1") == 1
    err = capsys.readouterr().err
    assert err.startswith("devtools/cli.py: run: refused; runtime posture is ")
    assert "only with the development posture" in err


# --- run --replay ---------------------------------------------------------------------------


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


def test_replay_needs_an_existing_directory(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nowhere"
    assert run_chat(f"{recording_app}:live", "r1", "--replay", str(missing)) == 2
    assert capsys.readouterr().err == (
        f"devtools/cli.py: run: --replay: {missing}: directory not found\n"
    )


def test_replay_from_an_empty_directory_fails_the_run(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run_chat(f"{recording_app}:live", "r2", "--replay", str(empty)) == 1
    err = capsys.readouterr().err
    assert err.startswith("devtools/cli.py: run: chat (run r2): ReplayMiss: ")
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
        f"devtools/cli.py: run: --replay: tolerant (run r3): 1 of 1 calls had no recording in "
        f"{empty}; the run is not a replay\n"
    )


def test_replay_is_refused_when_labels_protect_the_routes(
    recording_app: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{recording_app}:labelled", "r4", "--replay", str(tmp_path)) == 1
    assert capsys.readouterr().err == (
        "devtools/cli.py: run: --replay: refused; the runtime enforces information labels "
        "on adapter routes, which a replay would bypass\n"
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


# --- trace ----------------------------------------------------------------------------------


def test_trace_rebuilds_a_run_written_by_the_run_command(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "traced") == 0
    capsys.readouterr()

    assert main(["trace", "--audit", str(audit_file), "--run", "traced"]) == 0
    captured = capsys.readouterr()
    assert captured.err == f"{AUDIT_DEPRECATION}\n"
    record = json.loads(captured.out)
    assert record["run_id"] == "traced"
    assert record["torn_tail"] is False
    assert record["invalid_lines"] == []
    [root] = record["operations"]
    assert root["node_ids"] == [f"{chat_app}.chat"]
    assert [event["event_type"] for event in root["events"]] == ["block.started", "block.completed"]
    [block] = root["children"]
    assert block["node_ids"] == [f"{chat_app}.draft"]
    assert [event["event_type"] for event in block["events"]][0] == "block.started"
    [model_call] = block["children"]
    targets = {event["target"] for event in model_call["events"]}
    assert targets == {"model_call:chat-model.complete"}
    run_events = [event["event_type"] for event in record["events_without_operation"]]
    assert run_events[0] == "run.started"
    assert "release.decided" in run_events


def test_trace_renders_mermaid(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "drawn") == 0
    capsys.readouterr()

    assert main(["trace", "--audit", str(audit_file), "--run", "drawn", "--format", "mermaid"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "flowchart TD"
    assert lines[1].startswith('  run_root["run: drawn<br/>run.started')
    assert "  run_root --> op0" in lines
    assert "  op0 --> op1" in lines
    assert lines[-1] == "  classDef unknown stroke-dasharray: 4 4"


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
        f"{AUDIT_DEPRECATION}\n"
        "warning: the audit log has unreadable lines (torn last line: True, invalid lines: [2]).\n"
    )
    record = json.loads(captured.out)
    assert record["torn_tail"] is True
    assert record["invalid_lines"] == [2]
    assert record["operations"]


def test_trace_reports_a_missing_audit_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "absent.jsonl"
    assert main(["trace", "--audit", str(missing), "--run", "r1"]) == 1
    assert capsys.readouterr().err.startswith(
        f"{AUDIT_DEPRECATION}\next/audit_jsonl.py: read_audit_log: {missing}: "
    )


def test_trace_reports_a_log_without_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    garbage = tmp_path / "garbage.jsonl"
    garbage.write_text("not json\n[1, 2]\n", encoding="utf-8")
    assert main(["trace", "--audit", str(garbage), "--run", "r1"]) == 1
    assert capsys.readouterr().err == (
        f"{AUDIT_DEPRECATION}\ndevtools/cli.py: trace: run 'r1' has no events in {garbage}\n"
    )


def test_trace_reports_a_run_that_is_not_in_the_log(
    chat_app: str, audit_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_chat(f"{chat_app}:audited", "present") == 0
    capsys.readouterr()
    assert main(["trace", "--audit", str(audit_file), "--run", "absent"]) == 1
    assert "run 'absent' has no events" in capsys.readouterr().err
