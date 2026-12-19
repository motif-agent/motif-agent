import argparse
import math
import sys
from pathlib import Path

from tystio.agent.cli.common import (
    CliFailure,
    CliUsageError,
    load_viewer,
    loaded_app,
    require_development,
)

MODULE = "cli/dev.py"

CLI_MODULE = "tystio.agent.cli"

MAX_PORT = 65535


def _replay_directory(directory: str | None) -> str | None:
    if directory is None:
        return None
    if not Path(directory).is_dir():
        raise CliUsageError(f"{MODULE}: dev: --replay: {directory}: directory not found")
    return str(Path(directory).resolve())


def dev_command(arguments: argparse.Namespace) -> int:
    viewer = load_viewer("dev")
    if arguments.host not in viewer.LOOPBACK_NAMES:
        raise CliUsageError(
            f"{MODULE}: dev: --host: {arguments.host}: is not a loopback address; "
            "the page can run agents, so it is served on this machine only"
        )
    if not math.isfinite(arguments.timeout) or arguments.timeout <= 0:
        raise CliUsageError(f"{MODULE}: dev: --timeout: must be a positive finite number")
    if not 0 <= arguments.port <= MAX_PORT:
        raise CliUsageError(f"{MODULE}: dev: --port: {arguments.port}: must be 0 to {MAX_PORT}")
    replay = _replay_directory(arguments.replay)
    app = loaded_app(arguments.app)
    require_development(app, "dev")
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
