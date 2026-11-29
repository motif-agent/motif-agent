import argparse
import asyncio
import json
import re
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

from motif.agent.core.release import ReleaseResult
from motif.agent.devtools.app import AgentApp, load_app
from motif.agent.devtools.manifest import agent_spec, build_manifest
from motif.agent.devtools.trace import trace_mermaid, trace_record, trace_run
from motif.agent.ext.replay import FileRecordVault, Replayer
from motif.agent.sdk.runtime import Runtime, wall_clock
from motif.agent.sdk.security import Protection, SecurityPosture

USAGE_ERROR = 2
FAILURE = 1
REPLAY_READER = "replay"
REPLAY_ADAPTER_ID = "replay"
LOCATED_MESSAGE = re.compile(r"^[\w./-]+\.py: ")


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
    print(f"매니페스트를 {output}에 썼습니다.")
    return 0


def _trace(arguments: argparse.Namespace) -> int:
    trace = trace_run(arguments.audit, arguments.run)
    if not trace.operations and not trace.events_without_operation:
        raise CliFailure(
            f"devtools/cli.py: trace: run '{arguments.run}' has no events in {arguments.audit}"
        )
    if trace.torn_tail or trace.invalid_lines:
        print(
            f"경고: 감사 로그에 읽지 못한 줄이 있습니다(마지막 줄 손상: {trace.torn_tail}, "
            f"잘못된 줄: {list(trace.invalid_lines)}).",
            file=sys.stderr,
        )
    if arguments.format == "mermaid":
        sys.stdout.write(trace_mermaid(trace))
    else:
        sys.stdout.write(_json_text(trace_record(trace)))
    return 0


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
    if replayer is not None:
        print(f"재생: 녹화본 {arguments.replay}, 적중 {replayer.hits}, 누락 {replayer.misses}")
    if app.audit_path is not None:
        print(f"실행 기록 보기: motif-agent trace --audit {app.audit_path} --run {run_id}")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="motif-agent", description="에이전트 개발 도구")
    commands = parser.add_subparsers(dest="command", required=True)
    manifest = commands.add_parser("manifest", help="매니페스트 JSON 생성")
    manifest.add_argument("--app", required=True, help="AgentApp을 돌려주는 module:function")
    manifest.add_argument("-o", "--output", help="출력 파일(생략 시 표준 출력)")
    manifest.set_defaults(handler=_manifest)
    trace = commands.add_parser("trace", help="감사 로그에서 한 실행의 트리 재구성")
    trace.add_argument("--audit", required=True, help="감사 로그 JSONL 파일")
    trace.add_argument("--run", required=True, help="run_id")
    trace.add_argument("--format", choices=("json", "mermaid"), default="json")
    trace.set_defaults(handler=_trace)
    run = commands.add_parser("run", help="개발 구성에서 에이전트 한 번 실행(Try it out)")
    run.add_argument("--app", required=True, help="AgentApp을 돌려주는 module:function")
    run.add_argument("--agent", required=True, help="실행할 에이전트 이름")
    run.add_argument("--input", default="{}", help="키워드 인자 JSON 객체")
    run.add_argument("--run-id", help="run_id(생략 시 자동 생성)")
    run.add_argument("--replay", help="녹화본 디렉터리(FileRecordVault); 모델·도구 대신 재생")
    run.set_defaults(handler=_run)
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
