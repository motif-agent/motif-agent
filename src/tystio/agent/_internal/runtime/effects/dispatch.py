import asyncio
import logging
import time
from collections.abc import Awaitable
from dataclasses import dataclass

from tystio.agent._internal.runtime.effects.access import JournalAccess
from tystio.agent._internal.runtime.effects.transitions import Transitions
from tystio.agent._internal.runtime.mediation import Kernel
from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.effects.errors import (
    DefinitelyNotExecuted,
    IllegalTransition,
    JournalUnavailable,
    annotate,
)
from tystio.agent.kernel.effects.outcome import EffectOutcome
from tystio.agent.kernel.effects.state import UNCERTAIN_STATES, EffectCertainty, EffectState
from tystio.agent.kernel.operation import DeniedBeforeDispatch, MediationDenied, Operation, Route
from tystio.agent.ports.journal import JournalWrite

MODULE = "_internal/runtime/effects/dispatch.py"


async def _within(pending: Awaitable[bytes], dispatch_by: float | None) -> bytes:
    if dispatch_by is None:
        return await pending
    async with asyncio.timeout(max(0.0, dispatch_by - time.monotonic())):
        return await pending


@dataclass(frozen=True)
class Attempt:
    """One authorization and dispatch of an effect; ``prior`` is its state before a retry."""

    effect_id: str
    route: Route
    executor: str
    prior: EffectState | None

    @property
    def certainty_before(self) -> EffectCertainty:
        if self.prior is None:
            return EffectCertainty.NOT_EXECUTED
        if self.prior is EffectState.FAILED:
            return EffectCertainty.FAILED
        return EffectCertainty.UNKNOWN

    @property
    def not_applied(self) -> EffectState:
        """The state a call refused before it ran settles in."""
        return EffectState.UNKNOWN if self.prior in UNCERTAIN_STATES else EffectState.FAILED


class Dispatcher:
    """Authorizes, journals and dispatches one attempt, then settles it in the journal."""

    def __init__(
        self,
        kernel: Kernel,
        access: JournalAccess,
        transitions: Transitions,
        *,
        dispatch_limit: float | None,
    ) -> None:
        self._kernel = kernel
        self._access = access
        self._transitions = transitions
        self._dispatch_limit = dispatch_limit

    async def attempt(
        self, operation: Operation, payload: Snapshot, attempt: Attempt
    ) -> EffectOutcome:
        permit_id = await self._authorize(operation, attempt)
        # Why: DISPATCHED is durable before the call leaves, so a crash at any later point
        # recovers as UNKNOWN (maybe executed) and the call is never sent again as new.
        dispatch_by = await self._mark_dispatched(permit_id, attempt)
        return await self._dispatch(permit_id, payload, attempt, dispatch_by=dispatch_by)

    async def _authorize(self, operation: Operation, attempt: Attempt) -> str:
        """The permit for the call; a first attempt the kernel refuses is recorded as abandoned."""
        try:
            permit = self._kernel.authorize(operation, executor=attempt.executor)
        except Exception:
            if attempt.prior is None:
                await self._abandon_after_denial(attempt)
            raise
        return permit.permit_id

    async def _mark_dispatched(self, permit_id: str, attempt: Attempt) -> float | None:
        """Record AUTHORIZED then DISPATCHED; the permit is cancelled when either fails."""
        try:
            await self._record_before_dispatch(attempt, EffectState.AUTHORIZED)
            # Why: the deadline starts before DISPATCHED is written, so it ends no later than
            # the one a durable journal stores; when others see it pass, no call can start here.
            dispatch_by = (
                None if self._dispatch_limit is None else time.monotonic() + self._dispatch_limit
            )
            await self._record_before_dispatch(attempt, EffectState.DISPATCHED)
        except BaseException:
            self._kernel.cancel(permit_id, attempt.executor)
            raise
        return dispatch_by

    async def _dispatch(
        self, permit_id: str, payload: Snapshot, attempt: Attempt, *, dispatch_by: float | None
    ) -> EffectOutcome:
        try:
            pending = await self._kernel.start_awaiting_guards(
                permit_id, payload, executor=attempt.executor, dispatch_by=dispatch_by
            )
        except MediationDenied as denial:
            return await self._settle(attempt, attempt.not_applied, cause=denial)
        except BaseException as error:
            await self._settle(attempt, EffectState.UNKNOWN, cause=error)
            raise
        return await self._await_result(pending, attempt, dispatch_by=dispatch_by)

    async def _await_result(
        self, pending: Awaitable[bytes], attempt: Attempt, *, dispatch_by: float | None
    ) -> EffectOutcome:
        try:
            result = await _within(pending, dispatch_by)
        except (DefinitelyNotExecuted, DeniedBeforeDispatch) as refusal:
            return await self._settle(attempt, attempt.not_applied, cause=refusal)
        except Exception as error:  # noqa: BLE001 -- a failed dispatch settles the effect as UNKNOWN
            return await self._settle(attempt, EffectState.UNKNOWN, cause=error)
        except BaseException as error:
            await self._settle(attempt, EffectState.UNKNOWN, cause=error)
            raise
        return await self._settle(attempt, EffectState.CONFIRMED, result=result)

    async def _record_before_dispatch(self, attempt: Attempt, state: EffectState) -> None:
        try:
            await self._access.record(JournalWrite(attempt.effect_id, state))
        except JournalUnavailable as error:
            annotate(error, attempt.effect_id, attempt.certainty_before)
            raise
        await self._transitions.announce(attempt.effect_id, state, attempt.route)

    async def _abandon_after_denial(self, attempt: Attempt) -> None:
        try:
            await self._access.write(JournalWrite(attempt.effect_id, EffectState.ABANDONED))
        except IllegalTransition:
            raise
        except Exception:
            logging.getLogger(__name__).warning(
                f"{MODULE}: effect: '%s' was refused before dispatch but the journal did "
                "not record it as abandoned; recovery closes it",
                attempt.effect_id,
                exc_info=True,
            )
            return
        await self._transitions.announce(attempt.effect_id, EffectState.ABANDONED, attempt.route)

    async def _settle(
        self,
        attempt: Attempt,
        state: EffectState,
        *,
        result: bytes | None = None,
        cause: BaseException | None = None,
    ) -> EffectOutcome:
        effect_id = attempt.effect_id
        try:
            await self._access.write(JournalWrite(effect_id, state))
        except IllegalTransition:
            raise
        except Exception as failure:
            logging.getLogger(__name__).warning(
                f"{MODULE}: effect: '%s' ended %s after dispatch but the journal did not "
                "record it; it stays dispatched and is reported as unknown",
                effect_id,
                state.value,
                exc_info=True,
            )
            return EffectOutcome(effect_id, EffectState.UNKNOWN, None, cause=failure)
        await self._transitions.announce(effect_id, state, attempt.route)
        return EffectOutcome(effect_id, state, result, cause=cause)


__all__ = ["Attempt", "Dispatcher"]
