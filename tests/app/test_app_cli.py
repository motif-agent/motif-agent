import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from devtools_support import ModuleWriter, module_writer
from tystio.agent.cli.commands import main
from tystio.agent.devtools.app import load_app
from tystio.viewer.schema import validate_manifest

APP_MODULE = """
import os

from tystio.agent import App
from tystio.agent.sdk import Context, ReleaseResult

app = App.development(audit=os.environ["APP_AUDIT"], banner=False, summary=False)


async def echo_model(request):
    return {"text": f"hello, {request['message']}"}


app.model("chat-model", echo_model)


@app.check("answer.cited")
def cited(value, evidence):
    return bool(evidence)


@app.tool(name="documents.search", key_scope="run", key="query")
async def search(query: str) -> list[str]:
    return [f"doc:{query}"]


@app.block(role="draft a reply")
async def draft(ctx: Context, message: str) -> dict:
    reply = await ctx.model("chat-model", {"message": message})
    return {"answer": reply["text"]}


@app.agent(requires=["answer.cited"], description="answers with sources")
async def chat(ctx: Context, message: str) -> ReleaseResult:
    answer = await draft(ctx, message)
    sources = await ctx.tool(search, message)
    return await ctx.release(answer, evidence=sources)


def build():
    return app.agent_app(version="v1")
"""


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    monkeypatch.setenv("APP_AUDIT", str(tmp_path / "audit.jsonl"))
    yield from module_writer(tmp_path, monkeypatch)


def test_the_cli_loads_an_app_and_builds_the_manifest(
    modules: ModuleWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(APP_MODULE, "appcli")
    assert main(["manifest", "--app", f"{name}:build"]) == 0
    manifest = json.loads(capsys.readouterr().out)
    validate_manifest(manifest)
    kinds = {node["name"]: node["kind"] for node in manifest["nodes"]}
    assert kinds["chat"] == "agent"
    assert kinds["draft"] == "block"
    assert kinds["cited"] == "verifier"
    assert [agent["id"] for agent in manifest["agents"]] == ["chat"]
    assert manifest["version"] == "v1"
    assert manifest["policy"]["required_dimensions"] == ["answer.cited"]
    slots = {slot["id"] for slot in manifest["slots"]}
    assert {"tool_call:documents.search", "model_call:chat-model.complete"} <= slots
    assert "verifier:answer.cited" in slots
    edges = {(edge["from"], edge["to"]) for edge in manifest["edges"]}
    chat = next(n["id"] for n in manifest["nodes"] if n["name"] == "chat")
    draft = next(n["id"] for n in manifest["nodes"] if n["name"] == "draft")
    assert (chat, draft) in edges


def test_the_cli_runs_traces_and_checks_an_app(
    modules: ModuleWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(APP_MODULE, "appcli")
    reference = f"{name}:build"
    code = main(
        ["run", "--app", reference, "--agent", "chat", "--input", '{"message": "hi"}']
        + ["--run-id", "cli-run"]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "decision: release" in out
    assert f"--spans {tmp_path / 'spans.jsonl'} --run cli-run" in out
    assert main(["trace", "--audit", str(tmp_path / "audit.jsonl"), "--run", "cli-run"]) == 0
    trace = json.loads(capsys.readouterr().out)
    assert trace["run_id"] == "cli-run"
    assert main(["check", "--app", reference]) == 0
    assert main(["check", "--app", reference, "--forbid-development"]) == 4
    capsys.readouterr()
    assert load_app(reference).audit_path == tmp_path / "audit.jsonl"
