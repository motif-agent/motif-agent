import importlib
import json
import re
from collections.abc import Callable
from types import ModuleType
from typing import Any

from tystio.agent.devtools.app import AgentApp, AppLoadError, agents_by_name, load_app
from tystio.agent.ext.extras import VIEWER_EXTRA, viewer_is_missing
from tystio.agent.kernel.values import json_value
from tystio.agent.sdk.errors import install_hint
from tystio.agent.sdk.security.config import SecurityPosture

MODULE = "cli/common.py"

VIEWER_PARTS = "tystio.agent.cli._viewer"

FAILURE = 1

USAGE_ERROR = 2

LOCATED_MESSAGE = re.compile(r"^[\w./-]+\.py: ")


class CliUsageError(Exception): ...


class CliFailure(Exception): ...


def _viewer_missing(command: str, missing: ModuleNotFoundError) -> CliUsageError:
    if not viewer_is_missing(missing):
        raise missing
    return CliUsageError(
        f"{MODULE}: {command}: needs tystio-viewer, which is not installed; "
        f"{install_hint(VIEWER_EXTRA)}"
    )


def load_viewer(command: str) -> ModuleType:
    """The viewer-backed parts; a missing tystio-viewer is a usage error with the extra to add."""
    try:
        return importlib.import_module(VIEWER_PARTS)
    except ModuleNotFoundError as missing:
        raise _viewer_missing(command, missing) from None


def loaded_app(reference: str) -> AgentApp:
    module, separator, function = reference.partition(":")
    if not separator or not module or not function:
        raise CliUsageError(
            f"{MODULE}: --app: '{reference}' must be 'module:function' returning an AgentApp"
        )
    try:
        return load_app(reference)
    except ModuleNotFoundError as missing:
        raise _viewer_missing("--app", missing) from None


def finite_json(value: Any, *, indent: int | None = None) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, indent=indent, allow_nan=False)
    except ValueError as error:
        raise CliFailure(
            f"{MODULE}: output: holds NaN or Infinity, which JSON cannot carry ({error}); "
            "return such a number as text"
        ) from error


def json_text(value: Any) -> str:
    return finite_json(json_value(value), indent=2) + "\n"


def _agent_named(app: AgentApp, name: str) -> Callable[..., Any]:
    try:
        agents = agents_by_name(app)
    except AppLoadError as error:
        raise CliUsageError(str(error)) from error
    if name not in agents:
        raise CliUsageError(
            f"{MODULE}: run: --agent: unknown agent '{name}'; available: {sorted(agents)}"
        )
    return agents[name][1]


def developing_agent(app: AgentApp, name: str, command: str) -> Callable[..., Any]:
    agent = _agent_named(app, name)
    require_development(app, command)
    return agent


def require_development(app: AgentApp, command: str) -> None:
    posture = app.runtime.posture
    if posture is not SecurityPosture.DEVELOPMENT:
        raise CliFailure(
            f"{MODULE}: {command}: refused; runtime posture is {posture}, "
            "and try-it-out runs work only with the development posture"
        )


def failure_message(command: str, error: Exception) -> str:
    message = str(error)
    if LOCATED_MESSAGE.match(message):
        return message
    return f"{MODULE}: {command}: {type(error).__name__}: {message}"
