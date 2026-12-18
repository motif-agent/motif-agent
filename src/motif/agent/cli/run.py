import argparse
import asyncio
import contextlib
import json
import sys
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from motif.agent._internal.runtime.clock import wall_clock
from motif.agent._internal.runtime.runs.ids import new_id
from motif.agent.cli.common import (
    FAILURE,
    USAGE_ERROR,
    CliFailure,
    CliUsageError,
    developing_agent,
    failure_message,
    finite_json,
    json_text,
    load_viewer,
    loaded_app,
)
from motif.agent.devtools.app import AgentApp
from motif.agent.ext.audit.jsonl import events_for_run
from motif.agent.ext.replay.recording import FileRecordVault, Replayer
from motif.agent.kernel.audit import AuditRecordInvalid, AuditUnavailable
from motif.agent.kernel.digest import strict_json
from motif.agent.kernel.release import ReleaseDecision, ReleaseResult
from motif.agent.kernel.values import json_value
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.runtime import Runtime

MODULE = "cli/run.py"

BLOCKED = 3

REPLAY_READER = "replay"

REPLAY_ADAPTER_ID = "replay"


def _keyword_input(text: str) -> dict[str, Any]:
    try:
        value = strict_json(text)
    except (ValueError, RecursionError) as error:
        raise CliUsageError(f"{MODULE}: run: --input: invalid JSON: {error}") from error
    if not isinstance(value, dict):
        raise CliUsageError(f"{MODULE}: run: --input: must be a JSON object of arguments")
    return value


def print_result(result: Any) -> None:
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
    sys.stdout.write(json_text(result))


def _replay_into(runtime: Runtime, directory: str) -> Replayer:
    if not Path(directory).is_dir():
        raise CliUsageError(f"{MODULE}: run: --replay: {directory}: directory not found")
    vault = FileRecordVault(directory, wall_clock, timedelta(0), frozenset({REPLAY_READER}))
    replayer = Replayer(vault, reader=REPLAY_READER)
    try:
        runtime.replay_through(replayer.adapter(), REPLAY_ADAPTER_ID)
    except SdkError as refused:
        raise CliFailure(f"{MODULE}: run: --replay: {refused}") from refused
    return replayer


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


def run_command(arguments: argparse.Namespace) -> int:
    if arguments.json:
        return _run_json(arguments)
    if arguments.agent is None:
        raise CliUsageError(f"{MODULE}: run: --agent: is required without --json")
    keywords = _keyword_input("{}" if arguments.input is None else arguments.input)
    app = loaded_app(arguments.app)
    agent = developing_agent(app, arguments.agent, "run")
    run_id = arguments.run_id or _new_run_id()
    result, replayer = _execute(
        app, agent, arguments.agent, keywords, run_id=run_id, replay=arguments.replay
    )
    print_result(result)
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


def _run_request(text: str) -> dict[str, Any]:
    try:
        request = strict_json(text)
    except (ValueError, RecursionError) as error:
        raise CliUsageError(f"{MODULE}: run: --json: invalid JSON: {error}") from error
    viewer = load_viewer("run")
    try:
        viewer.validate_run_request(request)
    except viewer.RunContractError as error:
        raise CliUsageError(str(error)) from error
    return dict(request)


def trace_id(app: AgentApp | None, run_id: str | None) -> str | None:
    if app is None or app.audit_path is None or run_id is None:
        return None
    try:
        events = events_for_run(app.audit_path, run_id)
    except (OSError, AuditUnavailable, AuditRecordInvalid):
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
    viewer = load_viewer("run")
    response: dict[str, Any] = {name: None for name in viewer.RUN_RESPONSE_FIELDS}
    response["diagnostics"] = []
    response.update(fields)
    viewer.validate_run_response(response)
    return response


def result_response(result: Any, run_id: str, trace_id: str | None) -> dict[str, Any]:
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
    finite_json(output)
    return _run_response(run_id=run_id, status="ok", output=output, trace_id=trace_id)


def _run_json(arguments: argparse.Namespace) -> int:
    load_viewer("run --json")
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
            app = loaded_app(arguments.app)
            agent = developing_agent(app, request["agent"], "run")
            run_id = arguments.run_id or _new_run_id()
            result, _ = _execute(
                app,
                agent,
                request["agent"],
                request["input"],
                run_id=run_id,
                replay=arguments.replay,
            )
            response = result_response(result, run_id, trace_id(app, run_id))
            finished = (result, request["agent"], run_id)
        except CliUsageError as error:
            code = USAGE_ERROR
            response = _run_response(status="error", message=str(error))
        except Exception as error:  # noqa: BLE001 -- any agent failure becomes the JSON error response
            code = FAILURE
            response = _run_response(
                run_id=run_id,
                status="error",
                trace_id=trace_id(app, run_id),
                message=failure_message("run", error),
            )
    sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
    if finished is None:
        return code
    return _fail_on_block_code(*finished, fail_on_block=arguments.fail_on_block)
