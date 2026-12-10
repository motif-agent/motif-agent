import asyncio
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Mapping,
)
from contextlib import asynccontextmanager
from datetime import datetime

from motif.agent.core.assurance.receipt import (
    Verifier,
)
from motif.agent.core.effects.journal import discard_settled_calls
from motif.agent.core.effects.state import EffectState
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.runs.run_identity import RunIdentity
from motif.agent.sdk.errors import RuntimeClosed
from motif.agent.sdk.execution.analysis import AnalysisSnapshot, KnownDimensions
from motif.agent.sdk.execution.construction import RuntimeConstruction
from motif.agent.sdk.execution.context import ENTRY_ATTRIBUTE, Context
from motif.agent.sdk.execution.health import RuntimeHealth, check_health
from motif.agent.sdk.execution.lifecycle import enter_run, leave_run
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.execution.resolution import EffectResolution, resolve_effect
from motif.agent.sdk.execution.runs import (
    DEFAULT_PRINCIPAL,
    current_task,
    require_drain_seconds,
    require_journal_in_this_process,
    require_own_run_id,
    require_principal,
)
from motif.agent.sdk.failures import failure_reason

MODULE = "sdk/execution/runtime.py"

PROFILE_ATTRIBUTE = "profile"


class Runtime(RuntimeConstruction):
    _closed = False
    _released = False
    _draining: "asyncio.Future[None] | None" = None
    _releasing: "asyncio.Future[None] | None" = None
    _journal_closed = False

    def verifiers_for(self, dimension_id: str) -> tuple[Verifier, ...]:
        return self.verifiers.get(dimension_id, ())

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def released(self) -> bool:
        return self._released

    async def aclose(self, *, drain_seconds: float | None = None) -> None:
        if drain_seconds is not None:
            require_drain_seconds(drain_seconds)
        self._closed = True
        if drain_seconds is not None and self._draining is None:
            self._draining = asyncio.ensure_future(self._runs.drain(drain_seconds, current_task()))
            self._draining.add_done_callback(self._drain_ended)
        if self._draining is not None:
            await asyncio.shield(self._draining)
        if self._released:
            return
        if self._releasing is None:
            self._releasing = asyncio.ensure_future(self._release())
            self._releasing.add_done_callback(self._release_ended)
        await asyncio.shield(self._releasing)

    async def _release(self) -> None:
        try:
            await self.audit.aclose()
        finally:
            await self._close_journal()
        self._released = True

    async def _close_journal(self) -> None:
        closing = getattr(self._security.journal, "close", None)
        if self._journal_closed or not callable(closing):
            return
        await self.effects.read_journal(lambda journal: closing())
        self._journal_closed = True

    def _release_ended(self, releasing: "asyncio.Future[None]") -> None:
        if releasing.cancelled() or releasing.exception() is not None:
            self._releasing = None

    def _drain_ended(self, draining: "asyncio.Future[None]") -> None:
        if draining.cancelled() or draining.exception() is not None:
            self._draining = None

    async def health(self) -> RuntimeHealth:
        return await check_health(
            self.effects, self.audit, closed=self._closed, open_runs=self._runs.count
        )

    async def resolve_effect(
        self, effect_id: str, outcome: EffectResolution, *, operator: str
    ) -> EffectState:
        return await resolve_effect(
            self.effects, self.audit, effect_id, outcome, operator=operator, closed=self._released
        )

    def _claim_run(
        self,
        external_id: str,
        *,
        principal: PrincipalContext,
        resumes_suspended: bool = False,
        started_at: datetime | None = None,
        delegated: bool = False,
    ) -> RunIdentity:
        if self._closed:
            raise RuntimeClosed(
                f"{MODULE}: run: the runtime is closed; build a new one to start runs"
            )
        require_principal(self.posture, principal)
        require_journal_in_this_process(self._security)
        require_own_run_id(external_id, delegated=delegated)
        return self._runs.admit(
            external_id,
            started_at=started_at or self.clock(),
            resumes_suspended=resumes_suspended,
        )

    def _unclaim_run(self, identity: RunIdentity) -> None:
        self._runs.release(identity)
        discard_settled_calls(self._security.journal, identity.key)

    def suspended_runs(self) -> tuple[str, ...]:
        return self._runs.suspended_runs()

    def abandon_suspended(self, external_id: str) -> bool:
        return self._runs.abandon_suspended(external_id)

    def add_run_closer(self, closer: Callable[[str], Awaitable[None]]) -> None:
        self._runs.add_closer(closer)

    @asynccontextmanager
    async def run(
        self,
        external_id: str,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        *,
        closing_seconds: float = DEFAULT_CLOSING_SECONDS,
    ) -> AsyncIterator[Context]:
        async with self._run_scope(external_id, principal, closing_seconds) as context:
            yield context

    @asynccontextmanager
    async def _run_scope(
        self,
        external_id: str,
        principal: PrincipalContext,
        closing_seconds: float,
        *,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
        delegated: bool = False,
    ) -> AsyncIterator[Context]:
        identity = self._claim_run(external_id, principal=principal, delegated=delegated)
        try:
            context = Context(self, identity, principal)
            context._entry = entry
            await context._open_run(self._opened_attributes(entry, attributes))
            failure: str | None = None
            in_flight: BaseException | None = None
            lifecycle = context._lifecycle
            try:
                previous = enter_run(lifecycle)
                try:
                    yield context
                finally:
                    leave_run(lifecycle, previous)
            except BaseException as error:
                failure, in_flight = failure_reason(error), error
                raise
            finally:
                await context._finish(failure, closing_seconds, in_flight)
        finally:
            try:
                await self._runs.close_resources(external_id)
            finally:
                self._unclaim_run(identity)

    def _opened_attributes(
        self, entry: str | None, attributes: Mapping[str, str] | None
    ) -> dict[str, str] | None:
        opened = {
            **({} if entry is None else {ENTRY_ATTRIBUTE: entry}),
            **({} if self.profile is None else {PROFILE_ATTRIBUTE: self.profile.name}),
            **(attributes or {}),
        }
        return opened or None

    def analysis_configuration(self) -> AnalysisSnapshot:
        return AnalysisSnapshot(
            verifier_dimensions=frozenset(self.verifiers),
            required_dimensions=self.release_policy.required_dimensions,
            registered_routes=self.kernel.registered_routes(),
            registry=KnownDimensions(self._registry.known_dimensions()),
        )


__all__ = ["Runtime"]
