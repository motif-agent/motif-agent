import asyncio
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app_support import MODEL_PERMISSION, TEST_PRINCIPAL, Recorded, secure_kwargs
from devtools_support import ModuleWriter, module_writer
from otel_support import file_runtime, top
from tystio.agent import App, PostureRefused
from tystio.agent.app import trace as app_trace
from tystio.agent.cli.commands import main
from tystio.agent.devtools.span_trace import read_spans
from tystio.agent.devtools.trace import build_trace
from tystio.agent.ext.integrations.otel.bridge import OtelBridge
from tystio.agent.kernel.audit import AuditEventType
from tystio.agent.sdk import Context, ReleaseResult, SdkError


@pytest.fixture(autouse=True)
def fresh_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_trace._Hint, "shown", False)


async def echo_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"hello, {request['message']}"}


def memory_provider() -> tuple[TracerProvider, InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter


def chat_app(app: App) -> App:
    app.model("chat-model", echo_model)

    @app.check("answer.ok")
    def ok(value: Any, evidence: Any) -> bool:
        return True

    @app.tool(name="documents.search", key_scope="run", key="query")
    async def search(query: str) -> list[str]:
        return [query]

    @app.block
    async def draft(ctx: Context, message: str) -> dict[str, Any]:
        reply = await ctx.model("chat-model", {"message": message})
        await ctx.tool(search, message)
        return {"answer": reply["text"]}

    @app.agent(requires=["answer.ok"])
    async def chat(ctx: Context, message: str) -> ReleaseResult:
        return await ctx.release(await draft(ctx, message))

    return app


def development(tmp_path: Path, **options: Any) -> App:
    options.setdefault("audit", tmp_path / "audit.jsonl")
    options.setdefault("summary", True)
    return chat_app(App.development(banner=False, **options))


def span_names(path: Path) -> list[str]:
    return [node.name.split(" ")[0] for node in read_spans(path).spans]


def test_development_records_spans_next_to_the_audit_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    app = development(tmp_path)
    app.run("chat", run_id="r1", message="hi")
    spans = tmp_path / "spans.jsonl"
    assert app.span_path == spans
    assert sorted(span_names(spans)) == [
        "agent.block",
        "agent.invoke",
        "agent.operation",
        "agent.operation",
        "agent.run",
        "agent.verification",
    ]
    assert f"trace: tystio-agent trace --spans {spans} --run r1" in capsys.readouterr().out
    assert app.agent_app().span_path == spans


def test_the_default_does_not_capture_bodies(tmp_path: Path) -> None:
    app = development(tmp_path)
    app.run("chat", run_id="r1", message="private words")
    text = (tmp_path / "spans.jsonl").read_text(encoding="utf-8")
    assert "input.value" not in text and "output.value" not in text
    assert "hello, private words" not in text


def test_a_path_chooses_the_span_file_and_creates_its_directory(tmp_path: Path) -> None:
    target = tmp_path / "deep" / "dir" / "run-spans.jsonl"
    app = development(tmp_path, trace=str(target))
    app.run("chat", run_id="r1", message="hi")
    assert app.span_path == target
    assert "agent.run" in span_names(target)
    other = development(tmp_path, trace=tmp_path / "other.jsonl")
    assert other.span_path == tmp_path / "other.jsonl"


def test_a_tracer_provider_receives_the_spans_and_no_file_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provider, exporter = memory_provider()
    app = development(tmp_path, trace=provider)
    app.run("chat", run_id="r1", message="hi")
    assert app.span_path is None
    assert not (tmp_path / "spans.jsonl").exists()
    assert {s.name.split(" ")[0] for s in exporter.get_finished_spans()} >= {
        "agent.run",
        "agent.invoke",
    }
    assert f"trace: tystio-agent trace --audit {tmp_path / 'audit.jsonl'} --run r1" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize("off", [None, False])
def test_tracing_can_be_turned_off(
    tmp_path: Path, off: None | bool, capsys: pytest.CaptureFixture[str]
) -> None:
    app = development(tmp_path, trace=off)
    app.run("chat", run_id="r1", message="hi")
    assert app.span_path is None
    assert not (tmp_path / "spans.jsonl").exists()
    assert "--audit" in capsys.readouterr().out


def test_without_an_audit_log_the_default_records_nothing(tmp_path: Path) -> None:
    app = development(tmp_path, audit=None)
    app.run("chat", run_id="r1", message="hi")
    assert app.span_path is None
    assert not (tmp_path / ".tystio").exists()


def test_an_audit_sink_without_a_path_uses_the_tystio_directory(tmp_path: Path) -> None:
    app = development(tmp_path, audit=Recorded())
    app.run("chat", run_id="r1", message="hi")
    assert app.span_path == Path(".tystio/spans.jsonl")
    assert (tmp_path / ".tystio" / "spans.jsonl").is_file()


def test_an_unusable_trace_value_is_refused() -> None:
    with pytest.raises(SdkError, match=r"app/trace.py: trace: 42 must be one of True, False, None"):
        App.development(audit=None, banner=False, trace=42)  # type: ignore[arg-type]


class Seen:
    def __init__(self) -> None:
        self.types: list[AuditEventType] = []

    def observe(self, event: Any) -> None:
        self.types.append(event.event_type)


def test_the_bridge_joins_observers_given_through_runtime_options(tmp_path: Path) -> None:
    seen = Seen()
    app = development(tmp_path, runtime_options={"observers": [seen]})
    app.run("chat", run_id="r1", message="hi")
    assert AuditEventType.RUN_COMPLETED in seen.types
    assert "agent.run" in span_names(tmp_path / "spans.jsonl")


def test_a_trace_link_in_runtime_options_wins_over_the_default(tmp_path: Path) -> None:
    provider, exporter = memory_provider()
    own = OtelBridge(provider)
    app = development(tmp_path, runtime_options={"observers": [own], "trace_link": own})
    app.run("chat", run_id="r1", message="hi")
    assert app.span_path is None
    assert exporter.get_finished_spans()
    assert not (tmp_path / "spans.jsonl").exists()
    quiet = development(tmp_path, runtime_options={"observers": [own]})
    assert quiet.span_path is None


def test_an_explicit_trace_conflicts_with_a_trace_link_in_runtime_options(tmp_path: Path) -> None:
    own = OtelBridge(memory_provider()[0])
    with pytest.raises(SdkError, match="runtime_options already carries a trace_link"):
        development(tmp_path, trace=tmp_path / "x.jsonl", runtime_options={"trace_link": own})


def test_a_missing_sdk_prints_one_hint_and_the_run_still_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", None)
    first = development(tmp_path)
    second = development(tmp_path, trace=tmp_path / "again.jsonl")
    err = capsys.readouterr().err
    assert err.count("pip install 'tystio-agent[otel-file]'") == 1
    assert err.startswith("app/trace.py: trace: opentelemetry-sdk is not installed")
    assert "tystio-agent trace can still show a run from the audit log." in err
    result = first.run("chat", run_id="r1", message="hi")
    assert result.decision.value == "release"
    assert first.span_path is None and second.span_path is None
    assert not (tmp_path / "spans.jsonl").exists()
    assert "--audit" in capsys.readouterr().out


def test_secure_accepts_a_tracer_provider_only(tmp_path: Path) -> None:
    provider, exporter = memory_provider()
    kwargs = secure_kwargs(tmp_path, permissions=(MODEL_PERMISSION,))
    app = chat_app_secure(App.secure(trace=provider, **kwargs))
    app.run("plain", run_id="s1", principal=TEST_PRINCIPAL)
    assert exporter.get_finished_spans()
    assert app.span_path is None
    with pytest.raises(PostureRefused, match="only a TracerProvider"):
        App.secure(trace=tmp_path / "s.jsonl", **secure_kwargs(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(PostureRefused, match="only a TracerProvider"):
        App.secure(trace=True, **secure_kwargs(tmp_path))  # type: ignore[arg-type]
    own = OtelBridge(provider)
    with pytest.raises(SdkError, match="runtime_options already carries"):
        App.secure(
            trace=provider,
            runtime_options={"trace_link": own},
            **secure_kwargs(tmp_path),
        )
    off = App.secure(**secure_kwargs(tmp_path))
    assert off.span_path is None


def chat_app_secure(app: App) -> App:
    @app.agent
    async def plain(ctx: Context) -> None:
        return None

    return app


APP_MODULE = """
import os

from tystio.agent import App
from tystio.agent.sdk import Context, ReleaseResult

app = App.development(audit=os.environ["APP_AUDIT"], banner=False, summary=False)


async def echo_model(request):
    return {"text": f"hello, {request['message']}"}


app.model("chat-model", echo_model)


@app.agent
async def chat(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.model("chat-model", {"message": message})
    return await ctx.release({"answer": reply["text"]})


def build():
    return app.agent_app()
"""


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleWriter]:
    monkeypatch.setenv("APP_AUDIT", str(tmp_path / "logs" / "audit.jsonl"))
    yield from module_writer(tmp_path, monkeypatch)


def test_the_run_command_records_spans_and_points_at_trace_spans(
    modules: ModuleWriter, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name = modules.write(APP_MODULE, "traced")
    arguments = ["run", "--app", f"{name}:build", "--agent", "chat", "--input", '{"message": "x"}']
    assert main([*arguments, "--run-id", "cli-1"]) == 0
    out = capsys.readouterr().out
    spans = tmp_path / "logs" / "spans.jsonl"
    assert out.splitlines()[-1] == f"view the run: tystio-agent trace --spans {spans} --run cli-1"
    assert main(["trace", "--spans", str(spans), "--run", "cli-1", "--format", "tree"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "run cli-1 [OK]"
    assert any("agent.invoke" in line for line in lines)
    assert any("release.decided: decision=release" in line for line in lines)


def test_the_run_command_falls_back_to_the_audit_hint_without_spans(
    modules: ModuleWriter,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", None)
    name = modules.write(APP_MODULE, "untraced")
    arguments = ["run", "--app", f"{name}:build", "--agent", "chat", "--input", '{"message": "x"}']
    assert main([*arguments, "--run-id", "cli-2"]) == 0
    captured = capsys.readouterr()
    audit = tmp_path / "logs" / "audit.jsonl"
    assert (
        captured.out.splitlines()[-1]
        == f"view the run: tystio-agent trace --audit {audit} --run cli-2"
    )
    assert "pip install 'tystio-agent[otel-file]'" in captured.err


def test_the_audit_log_and_the_span_tree_describe_the_same_operations(tmp_path: Path) -> None:
    path = tmp_path / "spans.jsonl"
    runtime, audit = file_runtime(path)

    async def go() -> None:
        async with runtime.run("same") as ctx:
            await top(ctx)

    asyncio.run(go())
    for run_id in ("same", "same~leaf.1"):
        events = [e for e in audit.events if e.run_id == run_id]
        operations = build_trace(events, run_id).operations
        spans = [n for n in read_spans(path).spans if n.run_id == run_id]
        unit_spans = [n for n in spans if n.unit != "run"]
        assert len(operations) == len(unit_spans)
        started = [e for e in events if e.event_type is AuditEventType.BLOCK_STARTED]
        by_unit = {
            unit: sum(1 for e in started if e.attributes.get("unit", "block") == unit)
            for unit in ("agent", "delegate", "block")
        }
        for unit, count in by_unit.items():
            assert sum(1 for n in spans if n.unit == unit) == count
        authorized = [e for e in events if e.event_type is AuditEventType.OPERATION_AUTHORIZED]
        assert sum(1 for n in spans if n.unit == "operation") == len(authorized)
        verified = [e for e in events if e.event_type is AuditEventType.VERIFICATION_COMPLETED]
        assert sum(1 for n in spans if n.unit == "verification") == len(verified)
        assert sum(1 for n in spans if n.unit == "run") == 1
    text = path.read_text(encoding="utf-8")
    assert json.loads(text.splitlines()[0])["name"].startswith("agent.")
