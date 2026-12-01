import inspect
import logging
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

from motif.agent.core.assurance.release import DEFAULT_STATUS_MAP, ReleaseDecision, ReleaseResult
from motif.agent.core.effects import ToolOutcomeUnconfirmed as CoreToolOutcomeUnconfirmed
from motif.agent.core.mediation.kernel import MediationDenied
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.sdk.agents.decorators import ToolOutcomeUnconfirmed
from motif.agent.sdk.audit.emitter import AuditWriteFailed
from motif.agent.sdk.errors import EffectIdConflict, RunCapacityExceeded, RunIdActive, SdkError
from motif.agent.sdk.execution.context import Context
from motif.agent.sdk.execution.lifecycle import RunNotActive
from motif.agent.sdk.execution.runtime import Runtime
from motif.agent.sdk.security.config import SecurityConfigurationError, SecurityPosture

MODULE = "ext/integrations/fastapi.py"
INSTALL_HINT = "install the optional dependency with: pip install 'motif-agent[fastapi]'"
STATE_KEY = "motif_runtime"
RETRY_AFTER_SECONDS = "1"

try:
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse
except ImportError as error:
    raise ImportError(f"{MODULE}: fastapi: package is not installed; {INSTALL_HINT}") from error

PrincipalFactory = Callable[[Request], PrincipalContext]


def _runtime_of(target: Any) -> Runtime:
    candidate = target if isinstance(target, Runtime) else getattr(target, "runtime", None)
    if not isinstance(candidate, Runtime):
        raise TypeError(f"{MODULE}: target: expected a Runtime or an object with a .runtime")
    return candidate


def _error(
    status: int, code: str, error: Exception, headers: dict[str, str] | None = None
) -> "JSONResponse":
    return JSONResponse(
        {"error": code, "type": type(error).__name__}, status_code=status, headers=headers
    )


async def _denied(request: Request, error: Exception) -> "JSONResponse":
    reason = error.reason if isinstance(error, MediationDenied) else "denied"
    return JSONResponse({"denied": reason, "type": type(error).__name__}, status_code=403)


async def _run_id_active(request: Request, error: Exception) -> "JSONResponse":
    return _error(409, "run_id_active", error)


async def _effect_conflict(request: Request, error: Exception) -> "JSONResponse":
    body = {"error": "effect_id_conflict", "type": type(error).__name__}
    state = getattr(error, "state", None)
    if state is not None:
        body["state"] = str(getattr(state, "value", state))
    return JSONResponse(body, status_code=409)


async def _capacity(request: Request, error: Exception) -> "JSONResponse":
    return _error(503, "run_capacity_exceeded", error, {"Retry-After": RETRY_AFTER_SECONDS})


async def _audit_failed(request: Request, error: Exception) -> "JSONResponse":
    return _error(503, "audit_unavailable", error)


async def _unconfirmed(request: Request, error: Exception) -> "JSONResponse":
    return _error(502, "tool_outcome_unconfirmed", error)


async def _run_not_active(request: Request, error: Exception) -> "JSONResponse":
    return _error(500, "run_not_active", error)


async def _sdk_error(request: Request, error: Exception) -> "JSONResponse":
    return _error(500, "sdk_error", error)


HANDLERS: tuple[tuple[type[Exception], Callable[..., Any]], ...] = (
    (SdkError, _sdk_error),
    (RunNotActive, _run_not_active),
    (MediationDenied, _denied),
    (RunIdActive, _run_id_active),
    (EffectIdConflict, _effect_conflict),
    (RunCapacityExceeded, _capacity),
    (AuditWriteFailed, _audit_failed),
    (CoreToolOutcomeUnconfirmed, _unconfirmed),
    (ToolOutcomeUnconfirmed, _unconfirmed),
)


async def _shutdown(target: Any, runtime: Runtime, sink: Any) -> None:
    log = logging.getLogger(__name__)
    suspended = runtime.suspended_runs()
    if suspended:
        log.warning(f"{MODULE}: shutdown: {len(suspended)} suspended runs remain")
    for name in ("flush", "aclose", "close"):
        method = getattr(sink, name, None)
        if callable(method):
            try:
                done = method()
                if inspect.isawaitable(done):
                    await done
            except Exception:
                log.warning(f"{MODULE}: shutdown: audit sink {name} failed", exc_info=True)
            if name == "aclose":
                break
    closing = getattr(target, "aclose", None)
    try:
        await (closing() if callable(closing) else runtime.aclose())
    except Exception:
        log.warning(f"{MODULE}: shutdown: closing the runtime failed", exc_info=True)


def install(
    api: "FastAPI",
    target: Any,
    *,
    principal: PrincipalFactory | None = None,
    audit_sink: Any = None,
) -> Runtime:
    runtime = _runtime_of(target)
    if principal is None and runtime.posture is SecurityPosture.SECURE:
        raise SecurityConfigurationError(
            f"{MODULE}: install: the SECURE posture needs principal=, a function that builds "
            "the PrincipalContext of each request (for example from its verified token); "
            "without it every request would run as the default principal"
        )
    inner = api.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app: Any) -> AsyncIterator[Any]:
        setattr(api.state, STATE_KEY, runtime)
        try:
            async with inner(app) as state:
                yield state
        finally:
            await _shutdown(target, runtime, audit_sink)

    api.router.lifespan_context = lifespan
    api.state.motif_principal = principal
    setattr(api.state, STATE_KEY, runtime)
    for kind, handler in HANDLERS:
        api.add_exception_handler(kind, handler)
    return runtime


async def motif_context(request: Request) -> AsyncIterator[Context]:
    state = request.app.state
    runtime: Runtime = getattr(state, STATE_KEY)
    factory: PrincipalFactory | None = getattr(state, "motif_principal", None)
    run_id = uuid.uuid4().hex
    if factory is None:
        async with runtime.run(run_id) as context:
            yield context
    else:
        async with runtime.run(run_id, factory(request)) as context:
            yield context


def release_response(
    result: ReleaseResult, *, status_map: Mapping[ReleaseDecision, int] | None = None
) -> "JSONResponse":
    status, body = result.to_response(status_map)
    return JSONResponse(body, status_code=status)


__all__ = ["DEFAULT_STATUS_MAP", "install", "motif_context", "release_response"]
