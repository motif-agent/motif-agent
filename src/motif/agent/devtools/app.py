from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from motif.viewer.loader import ReferenceLoadError, load_reference

from motif.agent.sdk.execution.runtime import Runtime


class AppLoadError(Exception): ...


@dataclass(frozen=True)
class AgentApp:
    runtime: Runtime
    agents: Sequence[Callable[..., Any]]
    candidates: Mapping[str, Sequence[object]] = field(default_factory=dict)
    version: str | None = None
    audit_path: str | Path | None = None
    catalog: Sequence[Callable[..., Any]] = ()
    span_path: str | Path | None = None


def load_app(reference: str) -> AgentApp:
    try:
        factory = load_reference(reference, expected="'module:function' returning an AgentApp")
    except ReferenceLoadError as error:
        raise AppLoadError(f"devtools/app.py: {reference}: {error.reason}") from error
    if not callable(factory):
        raise AppLoadError(f"devtools/app.py: {reference}: is not callable")
    app = factory()
    if not isinstance(app, AgentApp):
        raise AppLoadError(
            f"devtools/app.py: {reference}: returned {type(app).__name__}, not AgentApp"
        )
    return app
