import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from functools import partial

from motif.agent.core.assurance.receipt import (
    Diagnostic,
    Receipt,
    SealedReceiptSet,
    VerificationCalls,
    Verifier,
)
from motif.agent.core.assurance.release import ReleasePolicy
from motif.agent.core.checks import require_flag
from motif.agent.core.digest import Snapshot
from motif.agent.core.effects.access import discard_settled_calls_off_loop
from motif.agent.core.effects.journal import discard_settled_calls, is_process_local, is_volatile
from motif.agent.core.mediation.kernel import Operation, Route
from motif.agent.core.mediation.labels import (
    DeclassificationGrant,
    LabelError,
    SecurityLabel,
    SignedLabel,
)
from motif.agent.core.mediation.principal import PrincipalContext
from motif.agent.core.runs.run_identity import RunIdentity
from motif.agent.sdk.errors import RuntimeClosed, SdkError
from motif.agent.sdk.execution.context import ENTRY_ATTRIBUTE, Context, open_context
from motif.agent.sdk.execution.frame import frame_of
from motif.agent.sdk.execution.lifecycle import enter_run, leave_run
from motif.agent.sdk.execution.parallel import SharedSlots
from motif.agent.sdk.execution.runs import (
    RunAdmission,
    current_task,
    require_drain_seconds,
    require_journal_in_this_process,
    require_own_run_id,
    require_principal,
)
from motif.agent.sdk.execution.wiring import RuntimeParts
from motif.agent.sdk.failures import failure_reason
from motif.agent.sdk.release.verification import RELEASE_TARGET
from motif.agent.sdk.security.assembly import ProtectionFacts
from motif.agent.sdk.security.config import SecurityConfigurationError, SecurityPosture
from motif.agent.sdk.security.release_basis import ReleaseBasis, unavailable_release_policy

MODULE = "sdk/execution/services.py"

PROFILE_ATTRIBUTE = "profile"


class RuntimeServices:
    """The parts and state of a runtime that its runs use; all its contexts share one."""

    def __init__(self, parts: RuntimeParts) -> None:
        settings, assembly, limits = parts.settings, parts.assembly, parts.limits
        self.require_released_returns = require_flag(
            MODULE, "require_released_returns", parts.require_released_returns
        )
        self.allow_agent_cycles = require_flag(
            MODULE, "allow_agent_cycles", parts.allow_agent_cycles
        )
        if parts.result_observers and assembly.posture is SecurityPosture.SECURE:
            raise SecurityConfigurationError(
                f"{MODULE}: result_observers: block results and release candidates "
                "leave the mediation boundary, so they are refused in the SECURE posture"
            )
        self._closed = False
        self._released = False
        self._journal_recovered = False
        self._journal_closed = False
        self._draining: asyncio.Future[None] | None = None
        self._releasing: asyncio.Future[None] | None = None
        self.profile = parts.profile
        self.max_agent_depth = limits.max_agent_depth
        self.max_release_records = limits.max_release_records
        self.max_parallel_verifications = limits.max_parallel_verifications
        self.verification_slots = SharedSlots(limits.max_verifications_in_flight)
        self.policy_scope = settings.policy_scope
        self._runs = RunAdmission(parts.open_runs, limits, sequence=parts.run_sequence)
        self.result_observers = parts.result_observers
        self.audit = parts.emitter
        self._security = assembly
        self._receipt_issuer = parts.issuer
        self.tracker = parts.mediation.tracker
        self._label_issuer = parts.mediation.label_issuer
        self._source_labels = dict(parts.source_labels)
        self._disclosure = parts.mediation.disclosure
        self._agent_scope = settings.agent_scope
        self.authority = parts.authority
        self._registry = parts.registry
        self.components = parts.components
        self.gate = parts.gate
        self.verifiers: dict[str, tuple[Verifier, ...]] = dict(settings.grouped)
        self.effects = parts.effects
        self.kernel = parts.mediation.kernel
        self.labels = parts.mediation.labels
        self.clock = settings.clock
        self.providers = parts.providers
        self._runs.add_closer(self.providers.close_run)

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def released(self) -> bool:
        return self._released

    @property
    def open_runs(self) -> int:
        return self._runs.count

    def suspended_runs(self) -> tuple[str, ...]:
        return self._runs.suspended_runs()

    def abandon_suspended(self, external_id: str) -> bool:
        return self._runs.abandon_suspended(external_id)

    def protection_facts(self) -> ProtectionFacts:
        return self._security.protection_facts()

    def release_basis(self) -> ReleaseBasis:
        return self._security.release_basis()

    def known_dimensions(self) -> frozenset[str]:
        return self._registry.known_dimensions()

    def recall_diagnostics(self, receipt_id: str) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.recall_diagnostics(receipt_id)

    @property
    def posture(self) -> SecurityPosture:
        return self._security.posture

    @property
    def policy_version(self) -> str:
        label = self._security.policy_label()
        return self.audit.policy_version if label is None else label

    @property
    def release_policy(self) -> ReleasePolicy:
        return self._security.release_basis().policy or unavailable_release_policy()

    def diagnostics_of(self, receipt: Receipt) -> tuple[Diagnostic, ...]:
        return self._receipt_issuer.diagnostics.get(receipt, ())

    def verifiers_for(self, dimension_id: str) -> tuple[Verifier, ...]:
        return self.verifiers.get(dimension_id, ())

    def release_state(self, *, agent_node_id: str | None = None) -> tuple[str, ReleaseBasis]:
        version, basis = self._security.release_state()
        if self._agent_scope is not None and agent_node_id is not None:
            basis = self._agent_scope.basis_for(agent_node_id)
        return self.policy_version if version is None else version, basis

    def permission_denial(self, operation: Operation) -> str | None:
        return self._security.permission_denial(operation)

    @property
    def receipts_in_use(self) -> bool:
        return self._security.receipts_in_use

    @property
    def release_enforced(self) -> bool:
        return self._security.release_enforced

    def _require_receipts(self) -> None:
        if not self.receipts_in_use:
            raise SdkError(
                f"{MODULE}: receipts: not in use; register a verifier and configure receipt "
                "keys to issue receipts"
            )

    async def issue_receipt(
        self,
        verifier: Verifier,
        calls: VerificationCalls,
        subject: Snapshot,
        evidence: Sequence[Snapshot] = (),
        *,
        run_id: str | None = None,
    ) -> Receipt:
        self._require_receipts()
        return await self._receipt_issuer.issue(verifier, calls, subject, evidence, run_id=run_id)

    def seal_receipts(
        self, run_id: str, subject_digest: str, receipts: Sequence[Receipt]
    ) -> SealedReceiptSet:
        self._require_receipts()
        return self._receipt_issuer.seal(run_id, subject_digest, receipts)

    def supersede_receipt(self, run_id: str, held: Receipt, newer: Receipt) -> None:
        self._require_receipts()
        self._receipt_issuer.supersede(run_id, held, newer)

    def release_disclosure_denial(self, run_id: str, payload_digest: str) -> str | None:
        if self._disclosure is None:
            return None
        return self._disclosure.release_denial(run_id, payload_digest, RELEASE_TARGET)

    @property
    def labels_in_use(self) -> bool:
        return self._security.labels_in_use

    def require_labels(self) -> None:
        if not self.labels_in_use:
            raise LabelError(
                f"{MODULE}: labels: not in use; declare destinations, declassifiers or "
                "source_labels to enable labels"
            )

    def issue_label(self, run_id: str, value: Snapshot, label: SecurityLabel) -> SignedLabel:
        self.require_labels()
        return self._label_issuer.label(run_id, value, label)

    def issue_declassification(
        self, run_id: str, declassifier_id: str, input_label: SecurityLabel, output: Snapshot
    ) -> DeclassificationGrant:
        self.require_labels()
        return self._label_issuer.declassify(run_id, declassifier_id, input_label, output)

    def observe_replayed_source(self, route: Route, run_id: str) -> None:
        label = self._source_labels.get(route)
        if label is not None:
            self.tracker.observe(run_id, label)

    @property
    def effect_journal_volatile(self) -> bool:
        return self._security.volatile_journal

    @property
    def effect_keys_required(self) -> bool:
        """Whether an unkeyed tool is refused: the journal is in use and outlives the process."""
        return self._security.journal_in_use and not self._security.volatile_journal

    def claim_run(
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

    def unclaim_run(self, identity: RunIdentity) -> None:
        self._runs.release(identity)
        discard_settled_calls(self._security.journal, identity.key)

    async def _release_run(self, identity: RunIdentity) -> None:
        """Like unclaim_run, with a blocking journal's cleanup kept off the event loop."""
        self._runs.release(identity)
        await discard_settled_calls_off_loop(self._security.journal, identity.key)

    def retire_run(self, key: str, *, recorded: bool) -> None:
        """Retire the open run ``key``, or keep it suspended when its end went unrecorded."""
        self._runs.end(key, recorded=recorded)

    def run_is_open(self, key: str) -> bool:
        return self._runs.is_open(key)

    async def _recover_before_first_run(self) -> None:
        # Why: a durable process-local journal is a file locked to one process, so an unfinished
        # effect it holds before the first run was left by a process that stopped. A memory journal
        # cannot outlive its process, and a shared one may still be dispatching the effect
        # elsewhere, so those are recovered only when an operator calls recover_effects.
        journal = self._security.journal
        if self._journal_recovered or is_volatile(journal) or not is_process_local(journal):
            return
        self._journal_recovered = True
        recovered = await self.effects.arecover()
        if recovered:
            logging.getLogger(__name__).warning(
                f"{MODULE}: recover: a stopped process left {len(recovered)} effects unfinished; "
                f"they are now {sorted({state.value for state in recovered.values()})}; "
                "settle unknown ones with runtime.resolve_effect"
            )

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
            try:
                await self._close_journal()
            finally:
                await self.providers.aclose()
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

    @asynccontextmanager
    async def run_scope(
        self,
        external_id: str,
        principal: PrincipalContext,
        closing_seconds: float,
        *,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
        delegated: bool = False,
    ) -> AsyncIterator[Context]:
        identity = self.claim_run(external_id, principal=principal, delegated=delegated)
        async with self.claimed_run(
            identity,
            partial(open_context, self, principal=principal),
            closing_seconds,
            entry=entry,
            attributes=attributes,
        ) as context:
            yield context

    @asynccontextmanager
    async def claimed_run[C: Context](
        self,
        identity: RunIdentity,
        context_for: Callable[[RunIdentity], C],
        closing_seconds: float,
        *,
        entry: str | None = None,
        attributes: Mapping[str, str] | None = None,
    ) -> AsyncIterator[C]:
        """The one way a run opens and closes; the run is released however it ends."""
        try:
            await self._recover_before_first_run()
            context = context_for(identity)
            frame = frame_of(context)
            run = frame.run
            run.entry = entry
            await frame.open_run(self._opened_attributes(entry, attributes))
            failure: str | None = None
            in_flight: BaseException | None = None
            try:
                previous = enter_run(run.lifecycle)
                try:
                    yield context
                finally:
                    leave_run(run.lifecycle, previous)
            except BaseException as error:
                failure, in_flight = failure_reason(error), error
                raise
            finally:
                await frame.finish(closing_seconds, failure=failure, in_flight=in_flight)
        finally:
            try:
                await self._runs.close_resources(identity.external.external_id)
            finally:
                await self._release_run(identity)

    def _opened_attributes(
        self, entry: str | None, attributes: Mapping[str, str] | None
    ) -> dict[str, str] | None:
        opened = {
            **({} if entry is None else {ENTRY_ATTRIBUTE: entry}),
            **({} if self.profile is None else {PROFILE_ATTRIBUTE: self.profile.name}),
            **(attributes or {}),
        }
        return opened or None


__all__ = ["PROFILE_ATTRIBUTE", "RuntimeServices"]
