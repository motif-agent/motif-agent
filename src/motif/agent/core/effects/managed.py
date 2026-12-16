import secrets
import warnings
from collections.abc import Callable, Mapping
from dataclasses import replace
from functools import partial

from motif.agent.core.digest import Snapshot
from motif.agent.core.effects.access import JournalAccess
from motif.agent.core.effects.dispatch import Attempt, Dispatcher
from motif.agent.core.effects.errors import (
    AsyncHookRefused,
    EffectAlreadyRecorded,
    EffectRecordExists,
    IllegalTransition,
    JournalUnavailable,
    RetryNotSafe,
    annotate,
)
from motif.agent.core.effects.journal import (
    EffectJournal,
    EffectMeta,
    EffectSlot,
    JournalWrite,
    declares_dispatch_limit,
    declares_process_locality,
    dispatch_limit_of,
    effect_slot,
    is_process_local,
    settlement_check,
)
from motif.agent.core.effects.outcome import (
    AsyncTransitionHook,
    EffectOutcome,
    Lookup,
    TransitionHook,
    Transitions,
)
from motif.agent.core.effects.registry import in_flight_for
from motif.agent.core.effects.state import (
    RESOLUTION_TARGETS,
    EffectCertainty,
    EffectState,
    LookupResult,
    RecoveryMode,
    closing_path,
)
from motif.agent.core.mediation.kernel import Kernel, Operation, Route

MODULE = "core/effects/managed.py"

EXECUTOR_ID_BYTES = 16


class JournalCapabilityWarning(UserWarning):
    """A journal declares capabilities that weaken a guarantee the core gives with them."""


def _settlement_gap(journal: object) -> tuple[str, bool] | None:
    """Why every dispatch would count as settled, and whether the journal itself declares it."""
    if settlement_check(journal) is not None:
        return None
    if declares_dispatch_limit(journal):
        return "declares max_dispatch_seconds", True
    if not is_process_local(journal):
        # Why: an undeclared journal is presumed shared, but one that never records (the closed
        # journal of a runtime without tools) never reaches the check; it is named on first use.
        return "is shared (not process_local)", declares_process_locality(journal)
    return None


class ManagedEffect:
    def __init__(
        self,
        kernel: Kernel,
        journal: EffectJournal,
        recovery: Mapping[Route, RecoveryMode],
        *,
        on_transition: TransitionHook | AsyncTransitionHook | None = None,
    ) -> None:
        self._kernel = kernel
        self._journal = journal
        self._recovery = dict(recovery)
        self._transitions = Transitions(on_transition)
        self._executor_id = f"managed-effect:{secrets.token_hex(EXECUTOR_ID_BYTES)}"
        self._access = JournalAccess(journal)
        self._dispatcher = Dispatcher(
            kernel, self._access, self._transitions, dispatch_limit=dispatch_limit_of(journal)
        )
        self._in_flight = in_flight_for(journal)
        self._settlement_gap = _settlement_gap(journal)
        if self._settlement_gap is not None and self._settlement_gap[1]:
            self._warn_settlement_gap(stacklevel=3)

    @property
    def journal(self) -> EffectJournal:
        return self._journal

    async def read_journal[R](self, read: Callable[[EffectJournal], R]) -> R:
        return await self._access.read(partial(read, self._journal))

    async def stalled(self) -> tuple[str, ...]:
        """Unfinished effects that no call in this process holds, such as a stopped process left."""
        unfinished = await self._access.read(self._journal.unfinished)
        return tuple(effect_id for effect_id in unfinished if self._in_flight[effect_id] <= 0)

    async def run(
        self, operation: Operation, payload: Snapshot, *, effect_id: str
    ) -> EffectOutcome:
        meta = EffectMeta(
            operation.route,
            operation.payload_digest,
            self._recovery.get(operation.route, RecoveryMode.NONE),
        )
        held = [effect_id]
        self._in_flight[effect_id] += 1
        try:
            journal_id = await self._begin(effect_id, meta, held)
            await self._transitions.announce(journal_id, EffectState.INTENT_RECORDED, meta.route)
            outcome = await self._authorize_and_dispatch(operation, payload, journal_id)
        finally:
            for held_id in held:
                self._release(held_id)
        return outcome if journal_id == effect_id else replace(outcome, effect_id=effect_id)

    async def retry(
        self, operation: Operation, payload: Snapshot, *, effect_id: str
    ) -> EffectOutcome:
        if await self._access.read(lambda: self._journal.state_of(effect_id)) is None:
            raise RetryNotSafe(f"{MODULE}: effect: '{effect_id}' has no record to retry")
        state, meta = await self._access.read(lambda: self._read(effect_id))
        retryable = state is EffectState.FAILED or (
            state is EffectState.UNKNOWN and meta.recovery is RecoveryMode.IDEMPOTENT_KEY
        )
        if not retryable:
            raise RetryNotSafe(
                f"{MODULE}: effect: '{effect_id}' in state {state} with recovery "
                f"{meta.recovery} is not safe to retry"
            )
        if operation.payload_digest != meta.payload_digest or operation.route != meta.route:
            raise RetryNotSafe(f"{MODULE}: effect: '{effect_id}' retry differs from the intent")
        if state is EffectState.UNKNOWN and not await self._dispatch_settled(effect_id):
            raise RetryNotSafe(
                f"{MODULE}: effect: '{effect_id}' may still be in flight until its "
                "dispatch deadline; retry after it"
            )
        self._in_flight[effect_id] += 1
        try:
            return await self._authorize_and_dispatch(operation, payload, effect_id, prior=state)
        finally:
            self._release(effect_id)

    async def latest_slot(self, effect_id: str) -> EffectSlot:
        return await self._access.read(partial(effect_slot, self._journal, effect_id))

    async def resolve(self, effect_id: str, target: EffectState) -> tuple[str, EffectState]:
        if target not in RESOLUTION_TARGETS:
            raise ValueError(f"{MODULE}: resolve: target must be one of {RESOLUTION_TARGETS}")
        slot = await self.latest_slot(effect_id)
        journal_id = slot.journal_id
        if slot.state is not EffectState.UNKNOWN or self._in_flight[journal_id] > 0:
            raise RetryNotSafe(
                f"{MODULE}: effect: '{journal_id}' in state {slot.state} cannot be "
                "resolved; only an unknown effect that is not being retried can"
            )
        if target is EffectState.FAILED and not await self._dispatch_settled(journal_id):
            raise RetryNotSafe(
                f"{MODULE}: effect: '{journal_id}' may still be in flight until its "
                "dispatch deadline"
            )
        meta = await self._access.read(partial(self._journal.meta_of, journal_id))
        await self._append(journal_id, target, meta.route)
        return journal_id, target

    async def reconcile(self, effect_id: str, lookup: Lookup) -> EffectState:
        state, meta = await self._access.read(lambda: self._read(effect_id))
        if state is not EffectState.UNKNOWN or meta.recovery is not RecoveryMode.STATUS_LOOKUP:
            raise RetryNotSafe(
                f"{MODULE}: effect: '{effect_id}' cannot be reconciled from state {state}"
            )
        try:
            found = await lookup(effect_id)
        except Exception:  # noqa: BLE001 -- an unreadable lookup leaves the effect UNKNOWN, never applied
            return EffectState.UNKNOWN
        try:
            found = LookupResult(found)
        except (ValueError, TypeError):  # a lookup answer that is not a LookupResult proves nothing
            return EffectState.UNKNOWN
        if found is LookupResult.NOT_APPLIED and not await self._dispatch_settled(effect_id):
            return EffectState.UNKNOWN
        target = {
            LookupResult.APPLIED: EffectState.CONFIRMED,
            LookupResult.NOT_APPLIED: EffectState.FAILED,
            LookupResult.UNCERTAIN: EffectState.HUMAN_REVIEW,
        }[found]
        await self._append(effect_id, target, meta.route)
        return target

    def recover(self) -> dict[str, EffectState]:
        if self._transitions.asynchronous:
            raise AsyncHookRefused(
                f"{MODULE}: recover: the transition hook is asynchronous; "
                "use arecover from a running event loop"
            )
        recovered: dict[str, EffectState] = {}
        hook_failures: list[Exception] = []
        for effect_id in self._journal.unfinished():
            if self._in_flight[effect_id] > 0:
                continue
            target = self._close_unfinished(effect_id)
            if target is None:
                continue
            recovered[effect_id] = target
            try:
                self._notify(effect_id, target)
            except Exception as failure:  # noqa: BLE001 -- run every hook; the first failure is raised after
                hook_failures.append(failure)
        if hook_failures:
            raise hook_failures[0]
        return recovered

    async def arecover(self) -> dict[str, EffectState]:
        recovered: dict[str, EffectState] = {}
        hook_failures: list[Exception] = []
        for effect_id in await self._access.read(self._journal.unfinished):
            if self._in_flight[effect_id] > 0:
                continue
            target = await self._access.read(partial(self._close_unfinished, effect_id))
            if target is None:
                continue
            recovered[effect_id] = target
            try:
                if self._transitions.hooked:
                    meta = await self._access.read(partial(self._journal.meta_of, effect_id))
                    await self._transitions.announce(effect_id, target, meta.route)
            except Exception as failure:  # noqa: BLE001 -- run every hook; the first failure is raised after
                hook_failures.append(failure)
        if hook_failures:
            raise hook_failures[0]
        return recovered

    async def _begin(self, effect_id: str, meta: EffectMeta, held: list[str]) -> str:
        """Record the intent under ``effect_id``, or under its next generation when taken."""
        if await self._record_intent(effect_id, effect_id, meta) is None:
            return effect_id
        journal_id = await self._next_generation(effect_id, meta)
        held.append(journal_id)
        self._in_flight[journal_id] += 1
        taken = await self._record_intent(effect_id, journal_id, meta)
        if taken is not None:
            raise EffectRecordExists(
                effect_id,
                journal_id=journal_id,
                state=EffectState.INTENT_RECORDED,
                certainty=EffectCertainty.IN_PROGRESS,
            ) from taken
        return journal_id

    async def _record_intent(
        self, effect_id: str, journal_id: str, meta: EffectMeta
    ) -> EffectAlreadyRecorded | None:
        """Record the intent under ``journal_id``; the refusal when that id already has a record."""
        try:
            await self._access.record(JournalWrite(journal_id, EffectState.INTENT_RECORDED, meta))
        except EffectAlreadyRecorded as taken:
            return taken
        except JournalUnavailable as error:
            annotate(error, effect_id, EffectCertainty.NOT_EXECUTED)
            raise
        return None

    async def _next_generation(self, effect_id: str, meta: EffectMeta) -> str:
        slot, abandoned = await self._access.read(partial(self._claim_generation, effect_id, meta))
        if abandoned:
            await self._transitions.announce(slot.journal_id, EffectState.ABANDONED, meta.route)
        return slot.next_id

    def _claim_generation(self, effect_id: str, meta: EffectMeta) -> tuple[EffectSlot, bool]:
        """The latest slot of the same intent that may start again, and whether it was abandoned."""
        slot = effect_slot(self._journal, effect_id)
        conflict = EffectRecordExists(
            effect_id, journal_id=slot.journal_id, state=slot.state, certainty=slot.certainty
        )
        if slot.state is None or not self._same_intent(slot, meta):
            raise conflict
        if slot.restartable:
            return slot, False
        if not self._may_abandon(slot, effect_id):
            raise conflict
        self._journal.append(slot.journal_id, EffectState.ABANDONED)
        return slot, True

    def _same_intent(self, slot: EffectSlot, meta: EffectMeta) -> bool:
        recorded = self._journal.meta_of(slot.journal_id)
        return recorded.route == meta.route and recorded.payload_digest == meta.payload_digest

    def _may_abandon(self, slot: EffectSlot, effect_id: str) -> bool:
        """Only an undispatched slot of a process-local journal that no other call holds."""
        holders = self._in_flight[slot.journal_id] - (slot.journal_id == effect_id)
        # Why: _in_flight counts only this process; in a shared journal another process may
        # hold the slot, so only a process-local journal may abandon it.
        return (
            closing_path(slot.history) == (EffectState.ABANDONED,)
            and is_process_local(self._journal)
            and holders <= 0
        )

    def _release(self, effect_id: str) -> None:
        self._in_flight[effect_id] -= 1
        if self._in_flight[effect_id] <= 0:
            del self._in_flight[effect_id]

    async def _authorize_and_dispatch(
        self,
        operation: Operation,
        payload: Snapshot,
        effect_id: str,
        *,
        prior: EffectState | None = None,
    ) -> EffectOutcome:
        executor = f"{self._executor_id}/{operation.run_id}/{effect_id}"
        attempt = Attempt(effect_id, operation.route, executor, prior)
        return await self._dispatcher.attempt(
            replace(operation, effect_id=effect_id), payload, attempt
        )

    async def _append(self, effect_id: str, state: EffectState, route: Route) -> None:
        await self._access.write(JournalWrite(effect_id, state))
        await self._transitions.announce(effect_id, state, route)

    def _notify(self, effect_id: str, state: EffectState) -> None:
        if self._transitions.hooked:
            self._transitions.notify(effect_id, state, self._journal.meta_of(effect_id).route)

    async def _dispatch_settled(self, effect_id: str) -> bool:
        settled = settlement_check(self._journal)
        if settled is None:
            if self._settlement_gap is not None:
                self._warn_settlement_gap(stacklevel=4)
            return True
        return bool(await self._access.read(partial(settled, effect_id)))

    def _warn_settlement_gap(self, *, stacklevel: int) -> None:
        """Warn once per ManagedEffect that reconcile, retry and resolve trust every dispatch."""
        gap, self._settlement_gap = self._settlement_gap, None
        if gap is None:
            return
        warnings.warn(
            f"{MODULE}: journal: {type(self._journal).__name__} {gap[0]} but has no callable "
            "dispatch_settled, so reconcile, retry and resolve count every dispatch as settled "
            "and an effect still in flight elsewhere may run twice; declare dispatch_settled, "
            "or process_local = True for a journal only this process writes",
            JournalCapabilityWarning,
            stacklevel=stacklevel,
        )

    def _read(self, effect_id: str) -> tuple[EffectState | None, EffectMeta]:
        return self._journal.state_of(effect_id), self._journal.meta_of(effect_id)

    def _close_unfinished(self, effect_id: str) -> EffectState | None:
        history = self._journal.history(effect_id)
        path = closing_path(history)
        if not path:
            return None
        expected = history[-1]
        for state in path:
            try:
                self._journal.append(effect_id, state)
            except IllegalTransition:
                if self._journal.state_of(effect_id) is expected:
                    raise
                return None
            expected = state
        return path[-1]


__all__ = ["JournalCapabilityWarning", "ManagedEffect"]
