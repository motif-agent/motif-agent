import argparse
import asyncio
import contextlib
import importlib
import inspect
import json
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

from motif.agent.app.pack import find_packs, load_pack
from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.audit import AuditUnavailable
from motif.agent.core.digest import strict_json
from motif.agent.core.runs.clock import wall_clock
from motif.agent.core.runs.ids import new_id
from motif.agent.core.values import json_value
from motif.agent.devtools.app import AgentApp, load_app
from motif.agent.devtools.audit_spans import trace_audit_as_spans
from motif.agent.devtools.checks import evaluate, render_record, render_text, runtime_warnings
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
from motif.agent.ext.audit.jsonl import events_for_run
from motif.agent.ext.replay.recording import FileRecordVault, Replayer
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.execution.runtime import Runtime
from motif.agent.sdk.security.config import Protection, SecurityPosture

MODULE = "cli/commands.py"
VIEWER_PARTS = "motif.agent.cli._viewer"
VIEWER_DISTRIBUTION = "motif.viewer"

FAILURE = 1
USAGE_ERROR = 2
BLOCKED = 3
CHECK_FAILED = 4
LIVE_NOT_READY = 5
REPLAY_READER = "replay"
REPLAY_ADAPTER_ID = "replay"
LOCATED_MESSAGE = re.compile(r"^[\w./-]+\.py: ")
SPAN_CANDIDATES = ("spans.jsonl", ".motif/spans.jsonl")
AUDIT_CANDIDATES = ("audit.jsonl", ".motif/audit.jsonl")
CLI_MODULE = "motif.agent.cli"
DEFAULT_RUN_TIMEOUT_SECONDS = 300.0
MAX_PORT = 65535


class CliUsageError(Exception): ...


class CliFailure(Exception): ...


def _viewer_missing(command: str, missing: ModuleNotFoundError) -> CliUsageError:
    if not (missing.name or "").startswith(VIEWER_DISTRIBUTION):
        raise missing
    return CliUsageError(
        f"{MODULE}: {command}: needs motif-viewer, which is not installed; "
        "pip install 'motif-agent[viewer]'"
    )


def _viewer(command: str) -> ModuleType:
    """The viewer-backed parts; a missing motif-viewer is a usage error with the extra to add."""
    try:
        return importlib.import_module(VIEWER_PARTS)
    except ModuleNotFoundError as missing:
        raise _viewer_missing(command, missing) from None


def _app(reference: str) -> AgentApp:
    module, separator, function = reference.partition(":")
    if not separator or not module or not function:
        raise CliUsageError(
            f"{MODULE}: --app: '{reference}' must be 'module:function' returning an AgentApp"
        )
    try:
        return load_app(reference)
    except ModuleNotFoundError as missing:
        raise _viewer_missing("--app", missing) from None


def _finite_json(value: Any, *, indent: int | None = None) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, indent=indent, allow_nan=False)
    except ValueError as error:
        raise CliFailure(
            f"{MODULE}: output: holds NaN or Infinity, which JSON cannot carry ({error}); "
            "return such a number as text"
        ) from error


def _json_text(value: Any) -> str:
    return _finite_json(json_value(value), indent=2) + "\n"


def _manifest(arguments: argparse.Namespace) -> int:
    with contextlib.redirect_stdout(sys.stderr):
        text = _json_text(_viewer("manifest").build_manifest(_app(arguments.app)))
    if arguments.output is None:
        sys.stdout.write(text)
        return 0
    output = Path(arguments.output)
    output.write_text(text, encoding="utf-8")
    print(f"wrote the manifest to {output}")
    return 0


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
        sys.stdout.write(_json_text(span_trace_record(trace)))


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


def _trace(arguments: argparse.Namespace) -> int:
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


def _agent_name(agent: Callable[..., Any]) -> str:
    spec = node_spec_of(agent)
    return inspect.unwrap(agent).__name__ if spec is None else spec.name


def _agent_named(app: AgentApp, name: str) -> Callable[..., Any]:
    agents = {_agent_name(agent): agent for agent in app.agents}
    if name not in agents:
        raise CliUsageError(
            f"{MODULE}: run: --agent: unknown agent '{name}'; available: {sorted(agents)}"
        )
    return agents[name]


def _keyword_input(text: str) -> dict[str, Any]:
    try:
        value = strict_json(text)
    except (ValueError, RecursionError) as error:
        raise CliUsageError(f"{MODULE}: run: --input: invalid JSON: {error}") from error
    if not isinstance(value, dict):
        raise CliUsageError(f"{MODULE}: run: --input: must be a JSON object of arguments")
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
        raise CliUsageError(f"{MODULE}: run: --replay: {directory}: directory not found")
    protection = _bypassed_route_protection(runtime)
    if protection is not None:
        raise CliFailure(
            f"{MODULE}: run: --replay: refused; the runtime enforces {protection} "
            "on adapter routes, which a replay would bypass"
        )
    vault = FileRecordVault(directory, wall_clock, timedelta(0), frozenset({REPLAY_READER}))
    routes = runtime.kernel.registered_routes()
    replayer = Replayer(vault, reader=REPLAY_READER)
    replayed = replayer.adapter()
    for route in routes:
        runtime.kernel.replace_adapter(route, replayed, REPLAY_ADAPTER_ID)
    return replayer


def _developing_agent(app: AgentApp, name: str, command: str) -> Callable[..., Any]:
    agent = _agent_named(app, name)
    _require_development(app, command)
    return agent


def _require_development(app: AgentApp, command: str) -> None:
    posture = app.runtime.posture
    if posture is not SecurityPosture.DEVELOPMENT:
        raise CliFailure(
            f"{MODULE}: {command}: refused; runtime posture is {posture}, "
            "and try-it-out runs work only with the development posture"
        )


def _new_run_id() -> str:
    return f"try-{new_id()[:12]}"


def _execute(
    app: AgentApp,
    agent: Callable[..., Any],
    name: str,
    keywords: dict[str, Any],
    *,
    run_id: str,
    replay: str | None,
) -> tuple[Any, Replayer | None]:
    replayer = None if replay is None else _replay_into(app.runtime, replay)

    async def run_agent() -> Any:
        async with app.runtime.run(run_id) as context:
            return await agent(context, **keywords)

    try:
        result = asyncio.run(run_agent())
    except Exception as error:
        raise CliFailure(
            f"{MODULE}: run: {name} (run {run_id}): {type(error).__name__}: {error}"
        ) from error
    if replayer is not None and replayer.misses:
        raise CliFailure(
            f"{MODULE}: run: --replay: {name} (run {run_id}): "
            f"{replayer.misses} of {replayer.hits + replayer.misses} calls had no recording in "
            f"{replay}; the run is not a replay"
        )
    return result, replayer


def _run(arguments: argparse.Namespace) -> int:
    if arguments.json:
        return _run_json(arguments)
    if arguments.agent is None:
        raise CliUsageError(f"{MODULE}: run: --agent: is required without --json")
    keywords = _keyword_input("{}" if arguments.input is None else arguments.input)
    app = _app(arguments.app)
    agent = _developing_agent(app, arguments.agent, "run")
    run_id = arguments.run_id or _new_run_id()
    result, replayer = _execute(
        app, agent, arguments.agent, keywords, run_id=run_id, replay=arguments.replay
    )
    _print_result(result)
    print(f"run_id: {run_id}")
    if replayer is not None:
        print(
            f"replay: recording {arguments.replay}, hits {replayer.hits}, misses {replayer.misses}"
        )
    if app.span_path is not None:
        print(f"view the run: motif-agent trace --spans {app.span_path} --run {run_id}")
    elif app.audit_path is not None:
        print(f"view the run: motif-agent trace --audit {app.audit_path} --run {run_id}")
    return _fail_on_block_code(
        fail_on_block=arguments.fail_on_block, result=result, name=arguments.agent, run_id=run_id
    )


def _fail_on_block_code(result: Any, name: str, run_id: str, *, fail_on_block: bool) -> int:
    """Exit with ``BLOCKED`` for a blocked release under ``--fail-on-block``, else 0."""
    if fail_on_block and _blocked(result):
        print(
            f"{MODULE}: run: {name} (run {run_id}): the release decision is {result.decision}",
            file=sys.stderr,
        )
        return BLOCKED
    if fail_on_block and _unenforced(result):
        print(
            f"warning: {MODULE}: run: {name} (run {run_id}): "
            f"released unenforced; enforcement would have given {result.unenforced}",
            file=sys.stderr,
        )
    return 0


def _blocked(result: Any) -> bool:
    return isinstance(result, ReleaseResult) and result.decision is not ReleaseDecision.RELEASE


def _unenforced(result: Any) -> bool:
    return isinstance(result, ReleaseResult) and result.unenforced is not None


def _belongs_to_motif(module: str | None) -> bool:
    """A missing ``motif`` module is a broken install; any other is an extra not installed."""
    return module is None or module == "motif" or module.startswith("motif.")


def _pack_record(found: Any, *, load: bool) -> dict[str, Any]:
    record: dict[str, Any] = {
        "name": found.name,
        "target": found.target,
        "distribution": found.distribution,
    }
    if not load:
        return record
    try:
        pack = load_pack(found)
    except ModuleNotFoundError as error:
        record["error" if _belongs_to_motif(error.name) else "missing"] = str(error)
    except Exception as error:  # noqa: BLE001 -- a pack that fails to load is listed with its error
        record["error"] = str(error)
    else:
        record.update(
            group=pack.group,
            license=pack.license,
            languages=list(pack.languages),
            locales=list(pack.locales),
        )
    return record


def _pack_list(arguments: argparse.Namespace) -> int:
    records = [_pack_record(found, load=arguments.load) for found in find_packs()]
    failed = any("error" in record for record in records)
    if arguments.format == "json":
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return FAILURE if failed else 0
    if not records:
        print("no packs installed")
    for record in records:
        line = f"{record['name']}  {record['target']}  ({record['distribution'] or 'unknown'})"
        if "group" in record:
            line += f"  group={record['group']}"
        if "missing" in record:
            line += f"  NEEDS EXTRA {record['missing']}"
        if "error" in record:
            line += f"  FAIL {record['error']}"
        print(line)
    return FAILURE if failed else 0


def _check(arguments: argparse.Namespace) -> int:
    app = _app(arguments.app)
    required = None if arguments.posture is None else SecurityPosture(arguments.posture)
    outcome = evaluate(
        app.runtime.security_report(),
        required,
        forbid_development=arguments.forbid_development,
        location=f"{MODULE}: check",
        warnings=runtime_warnings(app.runtime),
    )
    static = _static_reports(app) if arguments.static else None
    failed = bool(outcome.problems) or (static is not None and static[1])
    status = CHECK_FAILED if failed else 0
    if arguments.format == "json":
        record = render_record(outcome)
        if static is not None:
            record["static"] = static[0]
        sys.stdout.write(_json_text(record))
    else:
        sys.stdout.write(render_text(outcome))
        if static is not None:
            sys.stdout.write(_static_text(static[0]))
    for warning in outcome.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for problem in outcome.problems:
        print(problem, file=sys.stderr)
    if not arguments.live:
        if required is SecurityPosture.SECURE and status == 0:
            print(
                "note: checked the declared configuration only; the journal and audit store "
                "were not contacted (add --live to check them)",
                file=sys.stderr,
            )
        return status
    health = asyncio.run(app.runtime.health())
    for code in health.detail:
        print(f"live: {code}", file=sys.stderr)
    if not health.ready:
        print("live: not ready", file=sys.stderr)
        return status or LIVE_NOT_READY
    print("live: ready", file=sys.stderr)
    return status


def _static_reports(app: AgentApp) -> tuple[list[dict[str, Any]], bool]:
    """Each agent's static findings, and whether any is an error (a definite violation)."""
    viewer = _viewer("check --static")
    configuration = app.runtime.analysis_configuration()
    secure = app.runtime.posture is SecurityPosture.SECURE
    reports = [
        viewer.analyze(agent, configuration, requires_release=secure) for agent in app.agents
    ]
    records = [viewer.static_record(report) for report in reports]
    return records, any(viewer.has_violation(report) for report in reports)


def _static_text(records: Sequence[dict[str, Any]]) -> str:
    lines = ["static analysis (advice for development; it does not replace runtime checks):"]
    for record in records:
        lines.append(f"  {record['agent']}: {record['overall']}")
        lines.extend(
            f"    {finding['outcome']}: {finding['location']}: {finding['code']}: "
            f"{finding['message']}"
            for finding in record["findings"]
            if finding["outcome"] != "ok"
        )
    return "\n".join(lines) + "\n"


def _run_request(text: str) -> dict[str, Any]:
    try:
        request = strict_json(text)
    except (ValueError, RecursionError) as error:
        raise CliUsageError(f"{MODULE}: run: --json: invalid JSON: {error}") from error
    viewer = _viewer("run")
    try:
        viewer.validate_run_request(request)
    except viewer.RunContractError as error:
        raise CliUsageError(str(error)) from error
    return dict(request)


def _trace_id(app: AgentApp | None, run_id: str | None) -> str | None:
    if app is None or app.audit_path is None or run_id is None:
        return None
    try:
        events = events_for_run(app.audit_path, run_id)
    except (OSError, AuditUnavailable):
        return None
    return next((event.trace_id for event in events if event.trace_id), None)


def _released_output(content: bytes | None) -> Any:
    if content is None:
        return None
    text = content.decode("utf-8", errors="replace")
    try:
        return strict_json(text)
    except (ValueError, RecursionError):
        return text


def _run_response(**fields: Any) -> dict[str, Any]:
    viewer = _viewer("run")
    response: dict[str, Any] = {name: None for name in viewer.RUN_RESPONSE_FIELDS}
    response["diagnostics"] = []
    response.update(fields)
    viewer.validate_run_response(response)
    return response


def _result_response(result: Any, run_id: str, trace_id: str | None) -> dict[str, Any]:
    if isinstance(result, ReleaseResult):
        unenforced = None if result.unenforced is None else f"unenforced: {result.unenforced}"
        return _run_response(
            run_id=run_id,
            status="ok",
            outcome=str(result.decision),
            reason=result.reason,
            output=_released_output(result.content),
            diagnostics=[diagnostic.code for diagnostic in result.diagnostics],
            trace_id=trace_id,
            message=unenforced,
        )
    output = json_value(result)
    _finite_json(output)
    return _run_response(run_id=run_id, status="ok", output=output, trace_id=trace_id)


def _run_json(arguments: argparse.Namespace) -> int:
    _viewer("run --json")
    app: AgentApp | None = None
    run_id: str | None = None
    code = 0
    finished: tuple[Any, str, str] | None = None
    with contextlib.redirect_stdout(sys.stderr):
        try:
            ignored = [
                option
                for option, value in (("--agent", arguments.agent), ("--input", arguments.input))
                if value is not None
            ]
            if ignored:
                raise CliUsageError(
                    f"{MODULE}: run: {' and '.join(ignored)}: cannot be used with --json; "
                    "the agent and its input are read from standard input"
                )
            request = _run_request(sys.stdin.read())
            app = _app(arguments.app)
            agent = _developing_agent(app, request["agent"], "run")
            run_id = arguments.run_id or _new_run_id()
            result, _ = _execute(
                app,
                agent,
                request["agent"],
                request["input"],
                run_id=run_id,
                replay=arguments.replay,
            )
            response = _result_response(result, run_id, _trace_id(app, run_id))
            finished = (result, request["agent"], run_id)
        except CliUsageError as error:
            code = USAGE_ERROR
            response = _run_response(status="error", message=str(error))
        except Exception as error:  # noqa: BLE001 -- any agent failure becomes the JSON error response
            code = FAILURE
            response = _run_response(
                run_id=run_id,
                status="error",
                trace_id=_trace_id(app, run_id),
                message=_failure_message("run", error),
            )
    sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
    if finished is None:
        return code
    return _fail_on_block_code(*finished, fail_on_block=arguments.fail_on_block)


def _replay_directory(directory: str | None) -> str | None:
    if directory is None:
        return None
    if not Path(directory).is_dir():
        raise CliUsageError(f"{MODULE}: dev: --replay: {directory}: directory not found")
    return str(Path(directory).resolve())


def _dev(arguments: argparse.Namespace) -> int:
    viewer = _viewer("dev")
    if arguments.host not in viewer.LOOPBACK_NAMES:
        raise CliUsageError(
            f"{MODULE}: dev: --host: {arguments.host}: is not a loopback address; "
            "the page can run agents, so it is served on this machine only"
        )
    if arguments.timeout <= 0:
        raise CliUsageError(f"{MODULE}: dev: --timeout: must be positive")
    if not 0 <= arguments.port <= MAX_PORT:
        raise CliUsageError(f"{MODULE}: dev: --port: {arguments.port}: must be 0 to {MAX_PORT}")
    replay = _replay_directory(arguments.replay)
    app = _app(arguments.app)
    _require_development(app, "dev")
    root = Path.cwd()
    tools = [sys.executable, "-m", CLI_MODULE]
    source = viewer.ManifestSource([*tools, "manifest", "--app", arguments.app], root)
    run_command = [*tools, "run", "--app", arguments.app, "--json"]
    if replay is not None:
        run_command += ["--replay", replay]
    runner = viewer.RunCommand(run_command, root, arguments.timeout)
    try:
        server = viewer.make_server(
            source, arguments.host, arguments.port, arguments.allow_host, runner=runner
        )
    except OSError as error:
        raise CliFailure(
            f"{MODULE}: dev: {arguments.host}:{arguments.port}: {error.strerror}"
        ) from error
    print(f"agent viewer: http://{arguments.host}:{server.server_port}{viewer.viewer_url(runner)}")
    if replay is not None:
        print(f"replay: models and tools answer from {replay}")
    print("runs use the development runtime; press Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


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
        "--spans",
        help="span file (JSON Lines written by span_file_provider); without --spans and "
        "--audit, the first of ./spans.jsonl and .motif/spans.jsonl",
    )
    trace.add_argument(
        "--audit",
        help="audit log JSONL file, read when the span file is missing or has no spans for "
        "the run; without --spans and --audit, the first of ./audit.jsonl and .motif/audit.jsonl",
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
    run.add_argument(
        "--agent", help="name of the agent to run (required without --json; refused with it)"
    )
    run.add_argument(
        "--input", help="keyword arguments as a JSON object (default {}; refused with --json)"
    )
    run.add_argument("--run-id", help="run_id (generated if omitted)")
    run.add_argument(
        "--replay",
        help="recording directory (FileRecordVault); replays models and tools "
        "instead of calling them",
    )
    run.add_argument(
        "--fail-on-block",
        action="store_true",
        help=f"exit with {BLOCKED} when the release decision is not release (also with --json)",
    )
    run.add_argument(
        "--json",
        action="store_true",
        help="read {agent, input} from standard input and write one JSON response "
        "(the viewer's run endpoint contract)",
    )
    run.set_defaults(handler=_run)
    check = commands.add_parser("check", help="report the runtime's protection state")
    check.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    check.add_argument(
        "--posture",
        choices=("secure", "development"),
        help=f"required posture; secure exits with {CHECK_FAILED} when the runtime is in "
        "the development posture or has weakened protections",
    )
    check.add_argument(
        "--forbid-development",
        action="store_true",
        help=f"exit with {CHECK_FAILED} when the runtime posture is development",
    )
    check.add_argument("--format", choices=("text", "json"), default="text")
    check.add_argument(
        "--static",
        action="store_true",
        help=f"also analyze each agent's source; exit with {CHECK_FAILED} on an error "
        "(a definite violation); unknown and warning findings are reported only",
    )
    check.add_argument(
        "--live",
        action="store_true",
        help="also read the journal and audit store once; "
        f"exit with {LIVE_NOT_READY} when they are not ready",
    )
    check.set_defaults(handler=_check)
    dev = commands.add_parser(
        "dev", help="serve the viewer with a run button that runs agents in the development runtime"
    )
    dev.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    dev.add_argument("--host", default="127.0.0.1", help="loopback address to bind")
    dev.add_argument("--port", type=int, default=8000, help="port to bind (0 picks a free one)")
    dev.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="HOST",
        help="another host name the page accepts in the Host header besides the loopback "
        "names; repeat for more",
    )
    dev.add_argument("--replay", help="recording directory every run replays from")
    dev.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_RUN_TIMEOUT_SECONDS,
        help="seconds one run may take",
    )
    dev.set_defaults(handler=_dev)
    pack = commands.add_parser("pack", help="installed extension packs")
    pack_commands = pack.add_subparsers(dest="pack_command", required=True)
    listing = pack_commands.add_parser(
        "list", help="list packs from their motif.packs entry points (nothing is imported)"
    )
    listing.add_argument(
        "--load", action="store_true", help="also import each pack and check its declaration"
    )
    listing.add_argument("--format", choices=("text", "json"), default="text")
    listing.set_defaults(handler=_pack_list)
    return parser


def _failure_message(command: str, error: Exception) -> str:
    message = str(error)
    if LOCATED_MESSAGE.match(message):
        return message
    return f"{MODULE}: {command}: {type(error).__name__}: {message}"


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
    except Exception as error:  # noqa: BLE001 -- the command line turns any failure into a message and status
        print(_failure_message(arguments.command, error), file=sys.stderr)
        return FAILURE
