import argparse
import asyncio
import json
import re
import sys
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from motif.agent.core.release import ReleaseDecision, ReleaseResult
from motif.agent.devtools.app import AgentApp, load_app
from motif.agent.devtools.audit_spans import trace_audit_as_spans
from motif.agent.devtools.checks import evaluate, render_record, render_text, runtime_warnings
from motif.agent.devtools.manifest import agent_spec, build_manifest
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
    trace_mermaid,
    trace_record,
    trace_run,
)
from motif.agent.ext.replay import FileRecordVault, Replayer
from motif.agent.sdk.runtime import Runtime, wall_clock
from motif.agent.sdk.security import Protection, SecurityPosture

USAGE_ERROR = 2
FAILURE = 1
BLOCKED = 3
REPLAY_READER = "replay"
REPLAY_ADAPTER_ID = "replay"
LOCATED_MESSAGE = re.compile(r"^[\w./-]+\.py: ")
SPAN_CANDIDATES = ("spans.jsonl", ".motif/spans.jsonl")
AUDIT_CANDIDATES = ("audit.jsonl", ".motif/audit.jsonl")


class CliUsageError(Exception): ...


class CliFailure(Exception): ...


def _app(reference: str) -> AgentApp:
    module, separator, function = reference.partition(":")
    if not separator or not module or not function:
        raise CliUsageError(
            f"devtools/cli.py: --app: '{reference}' must be 'module:function' returning an AgentApp"
        )
    return load_app(reference)


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n"


def _manifest(arguments: argparse.Namespace) -> int:
    text = _json_text(build_manifest(_app(arguments.app)))
    if arguments.output is None:
        sys.stdout.write(text)
        return 0
    output = Path(arguments.output)
    output.write_text(text, encoding="utf-8")
    print(f"wrote the manifest to {output}")
    return 0


def _unreadable_warning(source: str, torn_tail: bool, invalid_lines: Sequence[int]) -> None:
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
        sys.stdout.write(_json_text(span_trace_record(trace)))


def _has_spans(trace: SpanTrace) -> bool:
    return bool(trace.roots or trace.orphans)


def _first_existing(names: Sequence[str]) -> str | None:
    return next((name for name in names if Path(name).is_file()), None)


def _trace_sources(arguments: argparse.Namespace) -> tuple[str | None, str | None]:
    if arguments.spans is not None or arguments.audit is not None:
        return arguments.spans, arguments.audit
    spans = _first_existing(SPAN_CANDIDATES)
    audit = _first_existing(AUDIT_CANDIDATES)
    if spans is None and audit is None:
        searched = ", ".join((*SPAN_CANDIDATES, *AUDIT_CANDIDATES))
        raise CliFailure(
            f"devtools/cli.py: trace: no span file or audit log found; looked for {searched}; "
            "give --spans or --audit"
        )
    return spans, audit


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
            f"devtools/cli.py: trace: run '{error.run_id}' has {len(error.executions)} "
            f"executions in the {source}; choose one with --execution <number or run_identity>\n"
            + _execution_lines(error.executions)
        ) from error
    except ExecutionNotFound as error:
        raise CliUsageError(
            f"devtools/cli.py: trace: --execution: run '{error.run_id}' has no execution "
            f"'{error.wanted}' in the {source}; available:\n" + _execution_lines(error.executions)
        ) from error


def _audit_spans(audit: str, arguments: argparse.Namespace) -> SpanTrace:
    with _executions_in(f"audit log {audit}"):
        return trace_audit_as_spans(audit, arguments.run, arguments.execution)


def _no_events(run_id: str, audit: str) -> CliFailure:
    return CliFailure(f"devtools/cli.py: trace: run '{run_id}' has no events in {audit}")


def _trace_audit_only(audit: str, arguments: argparse.Namespace) -> int:
    if arguments.format == "tree":
        trace = _audit_spans(audit, arguments)
        if not _has_spans(trace):
            raise _no_events(arguments.run, audit)
        _unreadable_warning("audit log", trace.torn_tail, trace.invalid_lines)
        _emit_span_trace(trace, "tree")
        return 0
    with _executions_in(f"audit log {audit}"):
        legacy = trace_run(audit, arguments.run, arguments.execution)
    if not legacy.operations and not legacy.events_without_operation:
        raise _no_events(arguments.run, audit)
    _unreadable_warning("audit log", legacy.torn_tail, legacy.invalid_lines)
    if arguments.format == "mermaid":
        sys.stdout.write(trace_mermaid(legacy))
    else:
        sys.stdout.write(_json_text(trace_record(legacy)))
    return 0


def _spans_or_reason(
    spans: str, audit: str | None, run_id: str, execution: str | None
) -> SpanTrace | str:
    try:
        with _executions_in(f"span file {spans}"):
            trace = trace_spans(spans, run_id, execution)
    except SpanFileUnavailable:
        if audit is None:
            raise
        return f"span file {spans} is unavailable"
    _unreadable_warning("span file", trace.torn_tail, trace.invalid_lines)
    if _has_spans(trace):
        return trace
    if audit is None:
        raise CliFailure(f"devtools/cli.py: trace: run '{run_id}' has no spans in {spans}")
    return f"no spans for run {run_id} in {spans}"


def _trace_spans_first(spans: str, audit: str | None, arguments: argparse.Namespace) -> int:
    found = _spans_or_reason(spans, audit, arguments.run, arguments.execution)
    if isinstance(found, SpanTrace):
        _emit_span_trace(found, arguments.format)
        return 0
    assert audit is not None
    rebuilt = _audit_spans(audit, arguments)
    if not _has_spans(rebuilt):
        raise CliFailure(
            f"devtools/cli.py: trace: run '{arguments.run}' has no spans in {spans} "
            f"and no events in {audit}"
        )
    print(f"devtools/cli.py: trace: {found}; rebuilt from the audit log {audit}", file=sys.stderr)
    _unreadable_warning("audit log", rebuilt.torn_tail, rebuilt.invalid_lines)
    _emit_span_trace(rebuilt, arguments.format)
    return 0


def _trace(arguments: argparse.Namespace) -> int:
    if arguments.run is None:
        raise CliUsageError("devtools/cli.py: trace: --run is required")
    spans, audit = _trace_sources(arguments)
    if spans is not None:
        return _trace_spans_first(spans, audit, arguments)
    assert audit is not None
    return _trace_audit_only(audit, arguments)


def _agent_named(app: AgentApp, name: str) -> Callable[..., Any]:
    agents = {agent_spec(agent).name: agent for agent in app.agents}
    if name not in agents:
        raise CliUsageError(
            f"devtools/cli.py: run: --agent: unknown agent '{name}'; available: {sorted(agents)}"
        )
    return agents[name]


def _keyword_input(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError as error:
        raise CliUsageError(f"devtools/cli.py: run: --input: invalid JSON: {error}") from error
    if not isinstance(value, dict):
        raise CliUsageError("devtools/cli.py: run: --input: must be a JSON object of arguments")
    return value


def _print_result(result: Any) -> None:
    if isinstance(result, ReleaseResult):
        print(f"decision: {result.decision}")
        print(f"reason: {result.reason}")
        if result.unenforced is not None:
            print(f"unenforced: {result.unenforced}")
        if result.content is not None:
            print(f"content: {result.content.decode('utf-8', errors='replace')}")
        for diagnostic in result.diagnostics:
            print(f"diagnostic: {diagnostic.code}")
        return
    sys.stdout.write(_json_text(result))


def _bypassed_route_protection(runtime: Runtime) -> str | None:
    if runtime.labels_in_use:
        return "information labels"
    if Protection.APPROVAL in runtime.security_report().active:
        return "approval"
    return None


def _replay_into(runtime: Runtime, directory: str) -> Replayer:
    if not Path(directory).is_dir():
        raise CliUsageError(f"devtools/cli.py: run: --replay: {directory}: directory not found")
    protection = _bypassed_route_protection(runtime)
    if protection is not None:
        raise CliFailure(
            f"devtools/cli.py: run: --replay: refused; the runtime enforces {protection} "
            "on adapter routes, which a replay would bypass"
        )
    vault = FileRecordVault(directory, wall_clock, timedelta(0), frozenset({REPLAY_READER}))
    replayer = Replayer(vault, reader=REPLAY_READER)
    replayed = replayer.adapter()
    for route in runtime.kernel.registered_routes():
        runtime.kernel.replace_adapter(route, replayed, REPLAY_ADAPTER_ID)
    return replayer


def _run(arguments: argparse.Namespace) -> int:
    keywords = _keyword_input(arguments.input)
    app = _app(arguments.app)
    agent = _agent_named(app, arguments.agent)
    posture = app.runtime.posture
    if posture is not SecurityPosture.DEVELOPMENT:
        raise CliFailure(
            f"devtools/cli.py: run: refused; runtime posture is {posture}, "
            "Try it out runs only with the development posture"
        )
    run_id = arguments.run_id or f"try-{uuid.uuid4().hex[:12]}"
    replayer = None if arguments.replay is None else _replay_into(app.runtime, arguments.replay)

    async def run_agent() -> Any:
        async with app.runtime.run(run_id) as context:
            return await agent(context, **keywords)

    try:
        result = asyncio.run(run_agent())
    except Exception as error:
        raise CliFailure(
            f"devtools/cli.py: run: {arguments.agent} (run {run_id}): "
            f"{type(error).__name__}: {error}"
        ) from error
    if replayer is not None and replayer.misses:
        raise CliFailure(
            f"devtools/cli.py: run: --replay: {arguments.agent} (run {run_id}): "
            f"{replayer.misses} of {replayer.hits + replayer.misses} calls had no recording in "
            f"{arguments.replay}; the run is not a replay"
        )
    _print_result(result)
    print(f"run_id: {run_id}")
    blocked = _blocked(result)
    if replayer is not None:
        print(
            f"replay: recording {arguments.replay}, hits {replayer.hits}, misses {replayer.misses}"
        )
    if app.span_path is not None:
        print(f"view the run: motif-agent trace --spans {app.span_path} --run {run_id}")
    elif app.audit_path is not None:
        print(f"view the run: motif-agent trace --audit {app.audit_path} --run {run_id}")
    if arguments.fail_on_block and blocked:
        print(
            f"devtools/cli.py: run: {arguments.agent} (run {run_id}): "
            f"the release decision is {result.decision}",
            file=sys.stderr,
        )
        return BLOCKED
    if arguments.fail_on_block and _unenforced(result):
        print(
            f"warning: devtools/cli.py: run: {arguments.agent} (run {run_id}): "
            f"released unenforced; enforcement would have given {result.unenforced}",
            file=sys.stderr,
        )
    return 0


def _blocked(result: Any) -> bool:
    return isinstance(result, ReleaseResult) and result.decision is not ReleaseDecision.RELEASE


def _unenforced(result: Any) -> bool:
    return isinstance(result, ReleaseResult) and result.unenforced is not None


def _check(arguments: argparse.Namespace) -> int:
    app = _app(arguments.app)
    required = None if arguments.posture is None else SecurityPosture(arguments.posture)
    outcome = evaluate(
        app.runtime.security_report(),
        required,
        arguments.forbid_development,
        warnings=runtime_warnings(app.runtime),
    )
    if arguments.format == "json":
        sys.stdout.write(_json_text(render_record(outcome)))
    else:
        sys.stdout.write(render_text(outcome))
    for warning in outcome.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for problem in outcome.problems:
        print(problem, file=sys.stderr)
    return outcome.exit_code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="motif-agent", description="agent development tools")
    commands = parser.add_subparsers(dest="command", required=True)
    manifest = commands.add_parser("manifest", help="write the manifest JSON")
    manifest.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    manifest.add_argument("-o", "--output", help="output file (standard output if omitted)")
    manifest.set_defaults(handler=_manifest)
    trace = commands.add_parser(
        "trace", help="show one run's span tree (spans first, audit log as fallback)"
    )
    trace.add_argument(
        "--spans", help="span file (JSON Lines written by span_file_provider); default: spans.jsonl"
    )
    trace.add_argument(
        "--audit", help="audit log JSONL file, read when there are no spans (default: audit.jsonl)"
    )
    trace.add_argument("--run", help="run_id")
    trace.add_argument(
        "--execution",
        help="which execution to show when the run_id was run more than once: "
        "its number in the listed order or its run_identity",
    )
    trace.add_argument("--format", choices=("json", "mermaid", "tree"), default="json")
    trace.set_defaults(handler=_trace)
    run = commands.add_parser(
        "run", help="run an agent once in the development configuration (try it out)"
    )
    run.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    run.add_argument("--agent", required=True, help="name of the agent to run")
    run.add_argument("--input", default="{}", help="keyword arguments as a JSON object")
    run.add_argument("--run-id", help="run_id (generated if omitted)")
    run.add_argument(
        "--replay",
        help="recording directory (FileRecordVault); replays models and tools "
        "instead of calling them",
    )
    run.add_argument(
        "--fail-on-block",
        action="store_true",
        help="exit with 3 when the release decision is not release",
    )
    run.set_defaults(handler=_run)
    check = commands.add_parser("check", help="report the runtime's protection state")
    check.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    check.add_argument("--posture", choices=("secure", "development"))
    check.add_argument(
        "--forbid-development",
        action="store_true",
        help="exit with 4 when the runtime posture is development",
    )
    check.add_argument("--format", choices=("text", "json"), default="text")
    check.set_defaults(handler=_check)
    return parser


def _failure_message(command: str, error: Exception) -> str:
    message = str(error)
    if LOCATED_MESSAGE.match(message):
        return message
    return f"devtools/cli.py: {command}: {type(error).__name__}: {message}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    try:
        arguments = parser.parse_args(argv)
    except SystemExit as exit_request:
        code = exit_request.code
        return code if isinstance(code, int) else USAGE_ERROR
    handler: Callable[[argparse.Namespace], int] = arguments.handler
    try:
        return handler(arguments)
    except CliUsageError as error:
        print(str(error), file=sys.stderr)
        return USAGE_ERROR
    except Exception as error:
        print(_failure_message(arguments.command, error), file=sys.stderr)
        return FAILURE
