from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from motif.agent.core.effects.journal import EffectJournal
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.runs.run_identity import OpenRuns, RunIdentity
from motif.agent.sdk.execution.lifecycle import RunLifecycle

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context
    from motif.agent.sdk.execution.runtime import Runtime


@dataclass(frozen=True)
class RunHooks:
    runtime: "Runtime"
    require_active: Callable[[], None]
    declared: Mapping[str, Any]


def runtime_of(ctx: "Context") -> "Runtime":
    """The runtime that started the run of ``ctx``."""
    return ctx._runtime


def lifecycle_of(ctx: "Context") -> RunLifecycle:
    """The lifecycle that every view of one run shares."""
    return ctx._lifecycle


def run_hooks_of(ctx: object) -> RunHooks | None:
    """The run's runtime, active check and declared providers; None for any other ``ctx``."""
    runtime = getattr(ctx, "_runtime", None)
    require_active = getattr(getattr(ctx, "_lifecycle", None), "require_active", None)
    if runtime is None or not callable(require_active):
        return None
    return RunHooks(runtime, require_active, getattr(runtime, "_http_providers", {}))


def journal_of(runtime: "Runtime") -> EffectJournal:
    """The effect journal of the runtime."""
    return runtime._security.journal


def keeps_effects(runtime: "Runtime") -> bool:
    """True when the runtime journals effects in a journal that is not volatile."""
    security = runtime._security
    return security.journal_in_use and not security.volatile_journal


def open_runs_of(runtime: "Runtime") -> OpenRuns:
    """The open runs that the runtime admitted."""
    return runtime._runs.open_runs


def claim_run(
    runtime: "Runtime",
    external_id: str,
    *,
    principal: PrincipalContext,
    resumes_suspended: bool = False,
    started_at: datetime | None = None,
    delegated: bool = False,
) -> RunIdentity:
    """Admits a run, or refuses it when the runtime is closed or full."""
    return runtime._claim_run(
        external_id,
        principal=principal,
        resumes_suspended=resumes_suspended,
        started_at=started_at,
        delegated=delegated,
    )


def unclaim_run(runtime: "Runtime", identity: RunIdentity) -> None:
    """Lets go of a run the runtime admitted; a suspended run stays held."""
    runtime._unclaim_run(identity)


@asynccontextmanager
async def run_scope(
    runtime: "Runtime",
    external_id: str,
    principal: PrincipalContext,
    closing_seconds: float,
    *,
    entry: str | None = None,
    attributes: Mapping[str, str] | None = None,
    delegated: bool = False,
) -> AsyncIterator["Context"]:
    """A run of ``runtime`` that records its start and end and closes its resources."""
    async with runtime._run_scope(
        external_id,
        principal,
        closing_seconds,
        entry=entry,
        attributes=attributes,
        delegated=delegated,
    ) as context:
        yield context
