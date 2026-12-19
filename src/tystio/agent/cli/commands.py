import argparse
import sys
from collections.abc import Callable, Sequence
from importlib.metadata import PackageNotFoundError, version

from tystio.agent.cli.common import FAILURE, USAGE_ERROR, CliUsageError, failure_message
from tystio.agent.cli.dev import dev_command
from tystio.agent.cli.inspection import (
    CHECK_FAILED,
    LIVE_NOT_READY,
    check_command,
    manifest_command,
    pack_list_command,
)
from tystio.agent.cli.run import BLOCKED, run_command
from tystio.agent.cli.trace import trace_command

MODULE = "cli/commands.py"

DEFAULT_RUN_TIMEOUT_SECONDS = 300.0


def _installed_version() -> str:
    try:
        return version("tystio-agent")
    except PackageNotFoundError:
        return "unknown (not installed as a distribution)"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tystio-agent", description="agent development tools")
    parser.add_argument(
        "--version", action="version", version=f"tystio-agent {_installed_version()}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    manifest = commands.add_parser("manifest", help="write the manifest JSON")
    manifest.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    manifest.add_argument("-o", "--output", help="output file (standard output if omitted)")
    manifest.set_defaults(handler=manifest_command)
    trace = commands.add_parser(
        "trace", help="show one run's span tree (spans first, audit log as fallback)"
    )
    trace.add_argument(
        "--spans",
        help="span file (JSON Lines written by span_file_provider); without --spans and "
        "--audit, the first of ./spans.jsonl and .tystio/spans.jsonl",
    )
    trace.add_argument(
        "--audit",
        help="audit log JSONL file, read when the span file is missing or has no spans for "
        "the run; without --spans and --audit, the first of ./audit.jsonl and .tystio/audit.jsonl",
    )
    trace.add_argument("--run", help="run_id")
    trace.add_argument(
        "--execution",
        help="which execution to show when the run_id was run more than once: "
        "its number in the listed order or its run_identity",
    )
    trace.add_argument("--format", choices=("json", "mermaid", "tree"), default="json")
    trace.set_defaults(handler=trace_command)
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
    run.set_defaults(handler=run_command)
    check = commands.add_parser("check", help="report the runtime's protection state")
    check.add_argument("--app", required=True, help="module:function that returns an AgentApp")
    check.add_argument(
        "--posture",
        choices=("secure",),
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
    check.set_defaults(handler=check_command)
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
    dev.set_defaults(handler=dev_command)
    pack = commands.add_parser("pack", help="installed extension packs")
    pack_commands = pack.add_subparsers(dest="pack_command", required=True)
    listing = pack_commands.add_parser(
        "list", help="list packs from their tystio.packs entry points (nothing is imported)"
    )
    listing.add_argument(
        "--load", action="store_true", help="also import each pack and check its declaration"
    )
    listing.add_argument("--format", choices=("text", "json"), default="text")
    listing.set_defaults(handler=pack_list_command)
    return parser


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
        print(failure_message(arguments.command, error), file=sys.stderr)
        return FAILURE
