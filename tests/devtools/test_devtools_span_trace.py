import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from otel_support import file_runtime, top
from tystio.agent.cli.commands import main
from tystio.agent.devtools.span_trace import (
    SpanFileUnavailable,
    build_span_trace,
    read_spans,
    trace_spans,
)


def record_run(path: Path, run_id: str, *, failing_check: bool = False) -> None:
    async def go() -> None:
        runtime, _ = file_runtime(path, failing_check=failing_check)
        async with runtime.run(run_id) as ctx:
            await top(ctx)

    asyncio.run(go())


@pytest.fixture
def spans_file(tmp_path: Path) -> Path:
    path = tmp_path / "spans.jsonl"
    record_run(path, "demo")
    return path


@pytest.fixture
def blocked_file(tmp_path: Path) -> Path:
    path = tmp_path / "blocked.jsonl"
    record_run(path, "stopped", failing_check=True)
    return path


def span_record(name: str, span_id: str, parent: str | None, **attributes: Any) -> dict[str, Any]:
    return {
        "name": name,
        "context": {"trace_id": "t" * 32, "span_id": span_id},
        "parent_id": parent,
        "start_time": f"2026-01-01T00:00:0{span_id[-1]}Z",
        "status": {"status_code": "OK"},
        "attributes": attributes,
        "events": [],
        "links": [],
    }


def write_lines(path: Path, *records: object) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def test_json_output_is_the_span_tree_of_the_run(
    spans_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["trace", "--spans", str(spans_file), "--run", "demo"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    record = json.loads(captured.out)
    assert record["run_id"] == "demo"
    assert (record["torn_tail"], record["invalid_lines"], record["orphans"]) == (False, [], [])
    [run] = record["spans"]
    assert (run["name"], run["unit"], run["status"]) == ("agent.run", "run", "OK")
    [entry] = run["children"]
    assert entry["name"] == "agent.invoke otel_support.top"
    assert [c["unit"] for c in entry["children"]] == [
        "agent",
        "delegate",
        "verification",
    ]
    delegate = entry["children"][1]
    [child_run] = delegate["children"]
    assert child_run["attributes"]["tystio.run_id"] == "demo~leaf.1"
    assert child_run["attributes"]["tystio.parent_run"] == "demo"
    assert record["span_count"] == 17
    assert "input.value" not in json.dumps(record)


def test_tree_output_is_an_indented_hierarchy_with_the_release_decision(
    spans_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["trace", "--spans", str(spans_file), "--run", "demo", "--format", "tree"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "run demo [OK]"
    assert lines[1] == "`-- agent.invoke otel_support.top [OK]"
    assert lines[2].strip() == (
        "* release.decided: decision=release reason_code=ok required_dimensions=tree.ok"
    )
    assert any(
        line.endswith("agent.operation tool_call:search.lookup [OK]") and "|   |   " in line
        for line in lines
    )
    assert any("run demo~leaf.1 [OK] parent_run=demo" in line for line in lines)
    assert any("verifier_id=tree-ok decision=pass" in line for line in lines)


def test_a_blocked_run_shows_errors_in_every_format(
    blocked_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["trace", "--spans", str(blocked_file), "--run", "stopped"]
    assert main([*base, "--format", "tree"]) == 0
    tree = capsys.readouterr().out
    assert tree.splitlines()[0] == "run stopped [ERROR block]"
    assert "decision=block reason_code=failed:tree.ok" in tree
    assert "[ERROR too_rude,too_loud]" in tree

    assert main([*base, "--format", "mermaid"]) == 0
    mermaid = capsys.readouterr().out.splitlines()
    assert mermaid[0] == "flowchart TD"
    assert mermaid[1] == '  s0["run stopped [ERROR block]"]'
    assert "  s0 --> s1" in mermaid
    assert any(line.startswith("  s9 -.-> s10") for line in mermaid)
    assert any(line.startswith("  class s0,") and line.endswith(" failed") for line in mermaid)
    assert mermaid[-1] == "  classDef failed stroke:#c00,stroke-width:2px"

    assert main(base) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["spans"][0]["status"] == "ERROR"
    assert record["spans"][0]["description"] == "block"


def test_a_passing_run_has_no_failure_class_in_the_diagram(
    spans_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["trace", "--spans", str(spans_file), "--run", "demo", "--format", "mermaid"]) == 0
    out = capsys.readouterr().out
    assert "class " not in out
    assert "OK" in out


def test_the_child_run_can_be_read_on_its_own(
    spans_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["trace", "--spans", str(spans_file), "--run", "demo~leaf.1", "--format", "tree"]) == 0
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "run demo~leaf.1 [OK] parent_run=demo"
    assert lines[1] == "`-- agent.invoke otel_support.leaf [OK]"


def test_unreadable_lines_are_reported_on_standard_error(
    spans_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = spans_file.read_text(encoding="utf-8").splitlines(keepends=True)
    damaged = [lines[0], "this is not json\n", "[1, 2]\n", *lines[1:], '{"name": "half']
    spans_file.write_text("".join(damaged), encoding="utf-8")
    assert main(["trace", "--spans", str(spans_file), "--run", "demo"]) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        "warning: the span file has unreadable lines (torn last line: True, "
        "invalid lines: [2, 3]).\n"
    )
    record = json.loads(captured.out)
    assert (record["torn_tail"], record["invalid_lines"]) == (True, [2, 3])
    assert record["spans"]


def test_a_complete_last_line_without_a_newline_is_still_read(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(
        json.dumps(
            span_record("agent.run", "a1", None, **{"tystio.run_id": "r", "tystio.unit": "run"})
        ),
        encoding="utf-8",
    )
    read = read_spans(path)
    assert len(read.spans) == 1 and not read.torn_tail


def test_spans_without_a_known_parent_are_listed_separately(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "orphans.jsonl"
    write_lines(
        path,
        span_record("agent.run", "a1", None, **{"tystio.run_id": "r", "tystio.unit": "run"}),
        span_record("agent.operation lost", "a2", "zz", **{"tystio.run_id": "r"}),
    )
    assert main(["trace", "--spans", str(path), "--run", "r", "--format", "tree"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "run r [OK]",
        "spans without a known parent:",
        "  agent.operation lost [OK]",
    ]
    assert main(["trace", "--spans", str(path), "--run", "r", "--format", "mermaid"]) == 0
    assert 's1["agent.operation lost [OK]"]' in capsys.readouterr().out
    trace = trace_spans(path, "r")
    assert [o.name for o in trace.orphans] == ["agent.operation lost"]


def test_text_from_a_span_file_cannot_inject_control_characters(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "evil.jsonl"
    evil = "x\x1b[31m\nfake"
    write_lines(
        path,
        span_record("agent.run", "a1", None, **{"tystio.run_id": "r", "tystio.unit": "run"}),
        span_record(f"agent.operation {evil}", "a2", "a1", **{"tystio.run_id": "r"}),
    )
    assert main(["trace", "--spans", str(path), "--run", "r", "--format", "tree"]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert len(out.splitlines()) == 2


def test_a_run_missing_from_the_file_is_a_failure(
    spans_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["trace", "--spans", str(spans_file), "--run", "absent"]) == 1
    assert capsys.readouterr().err == (
        f"cli/trace.py: trace: run 'absent' has no spans in {spans_file}\n"
    )


def test_a_missing_span_file_is_a_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "none.jsonl"
    assert main(["trace", "--spans", str(missing), "--run", "r"]) == 1
    assert capsys.readouterr().err.startswith(f"devtools/span_trace.py: read_spans: {missing}: ")


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--spans", "a"], "--run is required"),
    ],
)
def test_wrong_trace_arguments_are_usage_errors(
    arguments: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["trace", *arguments]) == 2
    assert capsys.readouterr().err == f"cli/trace.py: trace: {message}\n"


def test_trace_help_names_both_sources(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["trace", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--spans" in out and "--audit" in out and "tree" in out and "deprecated" not in out


def test_the_trace_function_matches_the_cli_and_counts_spans(spans_file: Path) -> None:
    trace = build_span_trace(read_spans(spans_file), "demo")
    assert trace.span_count == 17
    assert trace.run_id == "demo"
    assert len(trace.roots) == 1
    assert build_span_trace(read_spans(spans_file), "nobody").roots == ()


def test_a_deeply_nested_line_is_reported_as_invalid_not_raised(tmp_path: Path) -> None:
    path = tmp_path / "deep.jsonl"
    path.write_text("[" * 100_000 + "]" * 100_000 + "\n", encoding="utf-8")
    read = read_spans(path)
    assert read.spans == () and read.invalid_lines == (1,)


@pytest.mark.parametrize(
    "damage",
    [{"links": 5}, {"events": True}, {"links": {"a": 1}}, {"events": "text"}],
)
def test_a_span_whose_links_or_events_are_not_lists_is_an_invalid_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], damage: dict[str, Any]
) -> None:
    path = tmp_path / "s.jsonl"
    run = span_record("run", "s1", None, **{"tystio.run_id": "r1", "tystio.unit": "run"})
    other = span_record("run", "s2", None, **{"tystio.run_id": "other", "tystio.unit": "run"})
    write_lines(path, run, {**other, **damage})
    assert main(["trace", "--spans", str(path), "--run", "r1", "--format", "tree"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "run r1 [OK]\n"
    assert captured.err == (
        "warning: the span file has unreadable lines (torn last line: False, invalid lines: [2]).\n"
    )


def test_a_span_without_links_or_events_is_still_read(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    record = span_record("run", "s1", None, **{"tystio.run_id": "r1", "tystio.unit": "run"})
    write_lines(path, {**record, "links": None, "events": None})
    del record["links"], record["events"]
    write_lines(tmp_path / "bare.jsonl", record)
    for name in ("s.jsonl", "bare.jsonl"):
        read = read_spans(tmp_path / name)
        assert read.invalid_lines == ()
        assert [(node.links, node.events) for node in read.spans] == [((), ())]


@pytest.mark.parametrize("output", ["tree", "mermaid", "json"])
def test_a_release_event_with_malformed_attributes_is_shown_without_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], output: str
) -> None:
    path = tmp_path / "s.jsonl"
    record = span_record("run", "s1", None, **{"tystio.run_id": "r1", "tystio.unit": "run"})
    record["events"] = [{"name": "release.decided", "attributes": [1]}]
    write_lines(path, record)
    assert main(["trace", "--spans", str(path), "--run", "r1", "--format", output]) == 0
    assert "release.decided" in capsys.readouterr().out


def test_a_span_file_over_the_size_limit_is_unavailable(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    record = span_record("run", "s1", None, **{"tystio.run_id": "r1", "tystio.unit": "run"})
    write_lines(path, record)
    size = path.stat().st_size
    assert len(read_spans(path, max_bytes=size).spans) == 1
    with pytest.raises(SpanFileUnavailable, match=rf"larger than {size - 1} bytes"):
        read_spans(path, max_bytes=size - 1)


def test_a_span_tree_deeper_than_the_recursion_limit_renders(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    depth = sys.getrecursionlimit() + 100
    root = span_record("run", "s0", None, **{"tystio.run_id": "r1", "tystio.unit": "run"})
    chain = [
        span_record(f"step{index}", f"s{index}", f"s{index - 1}", **{"tystio.run_id": "r1"})
        for index in range(1, depth)
    ]
    path = tmp_path / "deep.jsonl"
    write_lines(path, root, *chain)
    for output in ("tree", "mermaid"):
        assert main(["trace", "--spans", str(path), "--run", "r1", "--format", output]) == 0
    assert f"step{depth - 1} [OK]" in capsys.readouterr().out
    assert main(["trace", "--spans", str(path), "--run", "r1", "--format", "json"]) == 1
    assert capsys.readouterr().err.startswith(
        f"devtools/span_trace.py: span_trace_record: the span tree is {depth} levels deep"
    )
    assert trace_spans(path, "r1").span_count == depth
