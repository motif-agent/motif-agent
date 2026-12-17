import argparse
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from motif.agent.cli.common import (
    CliFailure,
    CliUsageError,
    json_text,
)
from motif.agent.devtools.audit_spans import trace_audit_as_spans
from motif.agent.devtools.span_trace import (
    SpanFileUnavailable,
    SpanTrace,
    span_trace_mermaid,
    span_trace_record,
    span_trace_tree,
    trace_spans,
)
from motif.agent.devtools.trace import (
    Execution,
    ExecutionAmbiguous,
    ExecutionNotFound,
)

MODULE = "cli/trace.py"


SPAN_CANDIDATES = ("spans.jsonl", ".motif/spans.jsonl")


AUDIT_CANDIDATES = ("audit.jsonl", ".motif/audit.jsonl")


def _unreadable_warning(source: str, *, torn_tail: bool, invalid_lines: Sequence[int]) -> None:
    if torn_tail or invalid_lines:
        print(
            f"warning: the {source} has unreadable lines (torn last line: {torn_tail}, "
            f"invalid lines: {list(invalid_lines)}).",
            file=sys.stderr,
        )


def _emit_span_trace(trace: SpanTrace, output: str) -> None:
    if output == "mermaid":
        sys.stdout.write(span_trace_mermaid(trace))
    elif output == "tree":
        sys.stdout.write(span_trace_tree(trace))
    else:
        sys.stdout.write(json_text(span_trace_record(trace)))


def _has_spans(trace: SpanTrace) -> bool:
    return bool(trace.roots or trace.orphans)


def _first_existing(names: Sequence[str]) -> str | None:
    return next((name for name in names if Path(name).is_file()), None)


def _trace_sources(arguments: argparse.Namespace) -> tuple[str | None, str | None]:
    if arguments.spans is not None or arguments.audit is not None:
        return arguments.spans, arguments.audit
    return _first_existing(SPAN_CANDIDATES), _first_existing(AUDIT_CANDIDATES)


def _execution_lines(executions: Sequence[Execution]) -> str:
    return "\n".join(
        f"  {e.number}  {e.run_identity or '(no run_identity)'}  "
        f"started {e.started_at or 'unknown'}"
        for e in executions
    )


@contextmanager
def _executions_in(source: str) -> Iterator[None]:
    try:
        yield
    except ExecutionAmbiguous as error:
        raise CliUsageError(
            f"{MODULE}: trace: run '{error.run_id}' has {len(error.executions)} "
            f"executions in the {source}; choose one with --execution <number or run_identity>\n"
            + _execution_lines(error.executions)
        ) from error
    except ExecutionNotFound as error:
        raise CliUsageError(
            f"{MODULE}: trace: --execution: run '{error.run_id}' has no execution "
            f"'{error.wanted}' in the {source}; available:\n" + _execution_lines(error.executions)
        ) from error


def _audit_spans(audit: str, arguments: argparse.Namespace) -> SpanTrace:
    with _executions_in(f"audit log {audit}"):
        return trace_audit_as_spans(audit, arguments.run, arguments.execution)


def _no_events(run_id: str, audit: str) -> CliFailure:
    return CliFailure(f"{MODULE}: trace: run '{run_id}' has no events in {audit}")


def _trace_audit_only(audit: str, arguments: argparse.Namespace) -> int:
    trace = _audit_spans(audit, arguments)
    if not _has_spans(trace):
        raise _no_events(arguments.run, audit)
    _unreadable_warning("audit log", torn_tail=trace.torn_tail, invalid_lines=trace.invalid_lines)
    _emit_span_trace(trace, arguments.format)
    return 0


def _read_spans(spans: str, arguments: argparse.Namespace) -> SpanTrace:
    with _executions_in(f"span file {spans}"):
        trace = trace_spans(spans, arguments.run, arguments.execution)
    _unreadable_warning("span file", torn_tail=trace.torn_tail, invalid_lines=trace.invalid_lines)
    return trace


def _trace_spans_only(spans: str, arguments: argparse.Namespace) -> int:
    trace = _read_spans(spans, arguments)
    if not _has_spans(trace):
        raise CliFailure(f"{MODULE}: trace: run '{arguments.run}' has no spans in {spans}")
    _emit_span_trace(trace, arguments.format)
    return 0


def _trace_spans_first(spans: str, audit: str, arguments: argparse.Namespace) -> int:
    try:
        trace = _read_spans(spans, arguments)
    except SpanFileUnavailable:
        found = f"span file {spans} is unavailable"
    else:
        if _has_spans(trace):
            _emit_span_trace(trace, arguments.format)
            return 0
        found = f"no spans for run {arguments.run} in {spans}"
    rebuilt = _audit_spans(audit, arguments)
    if not _has_spans(rebuilt):
        raise CliFailure(
            f"{MODULE}: trace: run '{arguments.run}' has no spans in {spans} "
            f"and no events in {audit}"
        )
    print(f"{MODULE}: trace: {found}; rebuilt from the audit log {audit}", file=sys.stderr)
    _unreadable_warning(
        "audit log", torn_tail=rebuilt.torn_tail, invalid_lines=rebuilt.invalid_lines
    )
    _emit_span_trace(rebuilt, arguments.format)
    return 0


def trace_command(arguments: argparse.Namespace) -> int:
    if arguments.run is None:
        raise CliUsageError(f"{MODULE}: trace: --run is required")
    spans, audit = _trace_sources(arguments)
    if spans is not None and audit is not None:
        return _trace_spans_first(spans, audit, arguments)
    if spans is not None:
        return _trace_spans_only(spans, arguments)
    if audit is not None:
        return _trace_audit_only(audit, arguments)
    searched = ", ".join((*SPAN_CANDIDATES, *AUDIT_CANDIDATES))
    raise CliFailure(
        f"{MODULE}: trace: no span file or audit log found; looked for {searched}; "
        "give --spans or --audit"
    )
