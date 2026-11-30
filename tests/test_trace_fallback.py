import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from motif.agent.core.audit import AuditEvent
from motif.agent.devtools.audit_spans import audit_span_trace, trace_audit_as_spans
from motif.agent.devtools.cli import main
from motif.agent.devtools.span_trace import (
    SpanNode,
    span_trace_mermaid,
    span_trace_record,
    span_trace_tree,
    trace_spans,
)
from motif.agent.ext.audit_jsonl import JsonlAuditSink
from motif.agent.sdk.decorators import ToolOutcomeUnconfirmed
from otel_support import crashing, file_runtime, top


def record_both(spans: Path, audit: Path, run_id: str, *, failing_check: bool = False) -> None:
    async def go() -> list[AuditEvent]:
        runtime, recorded = file_runtime(spans, failing_check=failing_check)
        async with runtime.run(run_id) as ctx:
            await top(ctx)
        return recorded.events

    sink = JsonlAuditSink(audit)
    for event in asyncio.run(go()):
        sink.append(event)


def record_crash(spans: Path, audit: Path, run_id: str) -> None:
    async def go() -> list[AuditEvent]:
        runtime, recorded = file_runtime(spans)
        async with runtime.run(run_id) as ctx:
            with pytest.raises(ToolOutcomeUnconfirmed):
                await crashing(ctx)
        return recorded.events

    sink = JsonlAuditSink(audit)
    for event in asyncio.run(go()):
        sink.append(event)


@pytest.fixture
def both(tmp_path: Path) -> tuple[Path, Path]:
    spans, audit = tmp_path / "spans.jsonl", tmp_path / "audit.jsonl"
    record_both(spans, audit, "demo")
    return spans, audit


@pytest.fixture
def blocked(tmp_path: Path) -> tuple[Path, Path]:
    spans, audit = tmp_path / "bspans.jsonl", tmp_path / "baudit.jsonl"
    record_both(spans, audit, "stopped", failing_check=True)
    return spans, audit


def shape(node: SpanNode) -> tuple[Any, ...]:
    return (
        node.name,
        node.unit,
        node.status,
        node.description,
        tuple(sorted(node.attributes.get("agent.attr.child_run", ""))),
        tuple(shape(child) for child in node.children),
    )


def walk(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node["children"]:
        yield from walk(child)


def test_spans_win_when_both_are_given_and_no_notice_is_printed(
    both: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = both
    args = ["trace", "--spans", str(spans), "--audit", str(audit), "--run", "demo"]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    record = json.loads(captured.out)
    assert record["spans"][0]["name"] == "agent.run"
    assert record["spans"][0]["attributes"]["agent.event_type"] == "run.completed"
    assert record["span_count"] == 17


def test_the_audit_log_alone_prints_no_deprecation_and_keeps_its_shapes(
    both: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    _, audit = both
    assert main(["trace", "--audit", str(audit), "--run", "demo"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "operations" in json.loads(captured.out)
    assert main(["trace", "--audit", str(audit), "--run", "demo", "--format", "mermaid"]) == 0
    mermaid = capsys.readouterr()
    assert mermaid.err == "" and "run_root" in mermaid.out


def test_the_audit_log_alone_supports_the_tree_format(
    both: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    _, audit = both
    assert main(["trace", "--audit", str(audit), "--run", "demo", "--format", "tree"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert lines[0] == "run demo [OK]"
    assert lines[1] == "`-- agent.invoke otel_support.top [OK]"
    assert any("run demo~leaf.1 [OK] parent_run=demo" in line for line in lines)
    assert any("* release.decided: decision=release" in line for line in lines)


def test_a_missing_span_file_falls_back_to_the_audit_log(
    both: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, audit = both
    missing = tmp_path / "gone.jsonl"
    args = ["trace", "--spans", str(missing), "--audit", str(audit), "--run", "demo"]
    assert main([*args, "--format", "tree"]) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        f"devtools/cli.py: trace: span file {missing} is unavailable; "
        f"rebuilt from the audit log {audit}\n"
    )
    assert captured.out.startswith("run demo [OK]\n")


def test_a_run_missing_from_the_span_file_falls_back_to_the_audit_log(
    both: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = both
    other = tmp_path / "other.jsonl"
    other.write_text(spans.read_text(encoding="utf-8").replace('"demo', '"elsewhere'))
    args = ["trace", "--spans", str(other), "--audit", str(audit), "--run", "demo"]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        f"devtools/cli.py: trace: no spans for run demo in {other}; "
        f"rebuilt from the audit log {audit}\n"
    )
    assert json.loads(captured.out)["spans"][0]["unit"] == "run"


def test_a_run_in_neither_source_is_a_failure(
    both: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = both
    args = ["trace", "--spans", str(spans), "--audit", str(audit), "--run", "nobody"]
    assert main(args) == 1
    assert capsys.readouterr().err == (
        f"devtools/cli.py: trace: run 'nobody' has no spans in {spans} and no events in {audit}\n"
    )
    assert main(["trace", "--audit", str(audit), "--run", "nobody", "--format", "tree"]) == 1
    assert "has no events in" in capsys.readouterr().err


def test_without_arguments_the_current_directory_is_searched(
    both: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["trace", "--run", "demo"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["spans"][0]["name"] == "agent.run"


def test_without_arguments_the_motif_directory_is_searched(
    both: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spans, audit = both
    hidden = tmp_path / ".motif"
    hidden.mkdir()
    spans.rename(hidden / "spans.jsonl")
    audit.rename(hidden / "audit.jsonl")
    monkeypatch.chdir(tmp_path)
    assert main(["trace", "--run", "demo", "--format", "tree"]) == 0
    assert capsys.readouterr().out.startswith("run demo [OK]\n")


def test_without_arguments_the_audit_log_is_the_fallback(
    both: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spans, _ = both
    spans.write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["trace", "--run", "demo", "--format", "tree"]) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        "devtools/cli.py: trace: no spans for run demo in spans.jsonl; "
        "rebuilt from the audit log audit.jsonl\n"
    )
    assert captured.out.startswith("run demo [OK]\n")


def test_without_arguments_and_without_files_the_searched_paths_are_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["trace", "--run", "demo"]) == 1
    assert capsys.readouterr().err == (
        "devtools/cli.py: trace: no span file or audit log found; looked for spans.jsonl, "
        ".motif/spans.jsonl, audit.jsonl, .motif/audit.jsonl; give --spans or --audit\n"
    )


def test_without_arguments_only_an_audit_log_is_read_as_with_audit(
    both: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spans, _ = both
    spans.unlink()
    monkeypatch.chdir(tmp_path)
    assert main(["trace", "--run", "demo"]) == 0
    assert "operations" in json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("fmt", ["json", "mermaid", "tree"])
def test_the_fallback_has_the_same_structure_as_the_spans(
    both: tuple[Path, Path], fmt: str
) -> None:
    spans, audit = both
    real = trace_spans(spans, "demo")
    rebuilt = trace_audit_as_spans(audit, "demo")
    assert rebuilt.span_count == real.span_count == 17
    assert [shape(r) for r in rebuilt.roots] == [shape(r) for r in real.roots]
    assert rebuilt.orphans == real.orphans == ()
    renderers = {"json": span_trace_record, "mermaid": span_trace_mermaid, "tree": span_trace_tree}
    if fmt == "json":
        left, right = span_trace_record(real), span_trace_record(rebuilt)
        assert [n["name"] for r in left["spans"] for n in walk(r)] == [
            n["name"] for r in right["spans"] for n in walk(r)
        ]
        assert left.keys() == right.keys()
        assert left["spans"][0].keys() == right["spans"][0].keys()
    else:
        assert renderers[fmt](rebuilt) == renderers[fmt](real)


def test_the_fallback_marks_the_same_errors_as_the_spans(blocked: tuple[Path, Path]) -> None:
    spans, audit = blocked
    real = trace_spans(spans, "stopped")
    rebuilt = trace_audit_as_spans(audit, "stopped")
    assert span_trace_tree(rebuilt) == span_trace_tree(real)
    assert span_trace_mermaid(rebuilt) == span_trace_mermaid(real)
    assert rebuilt.roots[0].status == "ERROR"
    assert "[ERROR too_rude,too_loud]" in span_trace_tree(rebuilt)


def test_a_failed_operation_is_an_error_in_both_sources(tmp_path: Path) -> None:
    spans, audit = tmp_path / "s.jsonl", tmp_path / "a.jsonl"
    record_crash(spans, audit, "boom")
    real = trace_spans(spans, "boom")
    rebuilt = trace_audit_as_spans(audit, "boom")
    assert span_trace_tree(rebuilt) == span_trace_tree(real)
    assert "agent.operation tool_call:search.explode [ERROR" in span_trace_tree(rebuilt)


def test_delegation_and_nesting_are_rebuilt_from_the_audit_log(both: tuple[Path, Path]) -> None:
    _, audit = both
    record = span_trace_record(trace_audit_as_spans(audit, "demo"))
    [run] = record["spans"]
    names = [n["name"] for n in walk(run)]
    assert "agent.delegate otel_support.leaf" in names
    delegate = next(n for n in walk(run) if n["unit"] == "delegate")
    [child_run] = delegate["children"]
    assert child_run["attributes"]["motif.run_id"] == "demo~leaf.1"
    assert child_run["attributes"]["motif.parent_run"] == "demo"
    assert child_run["links"] == [
        {"trace_id": delegate["trace_id"], "span_id": delegate["span_id"]}
    ]
    nested = [n["name"] for n in walk(run) if n["unit"] == "agent"]
    assert nested[:3] == [
        "agent.invoke otel_support.top",
        "agent.invoke otel_support.middle",
        "agent.invoke otel_support.leaf",
    ]
    assert all(isinstance(n["duration_ms"], float) for n in walk(run) if n["unit"] != "run")


def test_the_fallback_can_trace_a_child_run_on_its_own(both: tuple[Path, Path]) -> None:
    _, audit = both
    trace = trace_audit_as_spans(audit, "demo~leaf.1")
    assert span_trace_tree(trace).splitlines()[0] == "run demo~leaf.1 [OK] parent_run=demo"


def test_unreadable_audit_lines_are_reported_in_the_fallback(
    both: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, audit = both
    lines = audit.read_text(encoding="utf-8").splitlines(keepends=True)
    audit.write_text("".join([lines[0], "oops\n", *lines[1:], '{"event_id": "half']))
    missing = tmp_path / "none.jsonl"
    args = ["trace", "--spans", str(missing), "--audit", str(audit), "--run", "demo"]
    assert main([*args, "--format", "tree"]) == 0
    captured = capsys.readouterr()
    assert captured.err.splitlines()[1] == (
        "warning: the audit log has unreadable lines (torn last line: True, invalid lines: [2])."
    )
    assert main(["trace", "--audit", str(audit), "--run", "demo", "--format", "tree"]) == 0
    assert "unreadable lines" in capsys.readouterr().err


def test_unreadable_span_lines_are_reported_before_a_fallback(
    both: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    spans, audit = both
    spans.write_text("garbage\n", encoding="utf-8")
    args = ["trace", "--spans", str(spans), "--audit", str(audit), "--run", "demo"]
    assert main(args) == 0
    err = capsys.readouterr().err
    assert "the span file has unreadable lines" in err
    assert "rebuilt from the audit log" in err


def test_events_of_a_run_without_a_start_still_form_a_tree(both: tuple[Path, Path]) -> None:
    from motif.agent.ext.audit_jsonl import read_audit_log

    _, audit = both
    events = [e for e in read_audit_log(audit).events if e.event_type != "run.started"]
    trace = audit_span_trace(events, "demo")
    assert trace.roots[0].unit == "run"
    assert trace.roots[0].children
    assert audit_span_trace([], "demo").roots == ()


def test_operations_with_unknown_parents_become_orphans(both: tuple[Path, Path]) -> None:
    from dataclasses import replace

    from motif.agent.ext.audit_jsonl import read_audit_log

    _, audit = both
    events = [
        replace(e, parent_operation_id="ghost") if e.event_type == "block.started" else e
        for e in read_audit_log(audit).events
        if e.run_id == "demo"
    ]
    trace = audit_span_trace(events, "demo")
    assert trace.orphans
    assert "spans without a known parent:" in span_trace_tree(trace)


def test_an_unfinished_operation_is_an_error_once_the_run_ended(both: tuple[Path, Path]) -> None:
    from motif.agent.ext.audit_jsonl import read_audit_log

    _, audit = both
    events = [
        e
        for e in read_audit_log(audit).events
        if e.run_id == "demo" and e.event_type != "operation.completed"
    ]
    tree = span_trace_tree(audit_span_trace(events, "demo"))
    assert "[ERROR unfinished]" in tree
