import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from functools import partial
from typing import Any, Protocol

from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.digest import (
    UnverifiableValue,
    canonical_json,
    digest_of_bytes,
    snapshot_of,
    strict_json,
)
from motif.agent.core.effects.errors import EffectRecordExists, JournalUnavailable, RetryNotSafe
from motif.agent.core.effects.ids import GLOBAL_EFFECT_PREFIX, GeneratedEffectId, effect_id_part
from motif.agent.core.effects.journal import EffectJournal, EffectSlot, effect_slot
from motif.agent.core.effects.outcome import EffectOutcome
from motif.agent.core.effects.state import (
    PRE_DISPATCH_STATES,
    EffectCertainty,
    EffectState,
    RecoveryMode,
)
from motif.agent.core.mediation.kernel import Operation, OperationKind
from motif.agent.core.mediation.permission_value import Permission, permissions_to_json
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef, SignedDelegation
from motif.agent.core.runs.run_identity import RunIdentity
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.agents.tool_keys import accepted_effect_id
from motif.agent.sdk.audit.emitter import AuditWriteFailed
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution._internals import claim_run, lifecycle_of, open_runs_of, unclaim_run
from motif.agent.sdk.execution.context import MODULE as CONTEXT_MODULE
from motif.agent.sdk.execution.context import Context, leased
from motif.agent.sdk.execution.limits import DEFAULT_CLOSING_SECONDS
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from motif.agent.sdk.execution.runtime import Runtime
from motif.agent.sdk.failures import failure_reason
from motif.agent.sdk.security.config import SecurityPosture

AgentFunction = Callable[..., Awaitable[Any]]


MODULE = "sdk/execution/backend.py"


class BackendError(SdkError): ...


class UnknownAgent(BackendError): ...


class UnsupportedOperation(BackendError): ...


class RunConflict(BackendError): ...


class RunNotFinished(BackendError): ...


class UnknownRun(BackendError): ...


class BackendCapability(StrEnum):
    IDEMPOTENT_RUN = "idempotent_run"
    RESUMABLE = "resumable"


class ExecutionStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    REVIEW_REQUIRED = "review_required"


class RunState(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    REVIEW_REQUIRED = "review_required"


OUTPUTLESS_STATUSES = frozenset({ExecutionStatus.FAILED, ExecutionStatus.INTERRUPTED})
FINISHED_STATES = frozenset({RunState.COMPLETED, RunState.FAILED, RunState.REVIEW_REQUIRED})
FOREIGN_RELEASE = "foreign_release"
REVIEW_EFFECT_STATES = frozenset({EffectState.UNKNOWN, EffectState.HUMAN_REVIEW})
UNRESOLVED_CERTAINTIES = frozenset({EffectCertainty.UNKNOWN, EffectCertainty.IN_PROGRESS})
SCOPE_SEPARATOR = "/"
ESCAPED_COLON = effect_id_part(":")
ESCAPED_PERCENT = effect_id_part("%")


def _proof_record(proof: SignedDelegation) -> dict[str, Any]:
    return {
        "requester": asdict(proof.requester),
        "parent": asdict(proof.parent),
        "child": asdict(proof.child),
        "tenant_id": proof.tenant_id,
        "scope": None if proof.scope is None else permissions_to_json(proof.scope),
        "not_before": proof.not_before.isoformat(),
        "expires_at": proof.expires_at.isoformat(),
        "nonce": proof.nonce,
        "issuer_id": proof.issuer_id,
        "tag": proof.tag,
    }


def _proof_from(data: Mapping[str, Any]) -> SignedDelegation:
    scope = data["scope"]
    return SignedDelegation(
        requester=PrincipalRef(**data["requester"]),
        parent=PrincipalRef(**data["parent"]),
        child=PrincipalRef(**data["child"]),
        tenant_id=data["tenant_id"],
        scope=None if scope is None else frozenset(Permission(*pair) for pair in scope),
        not_before=datetime.fromisoformat(data["not_before"]),
        expires_at=datetime.fromisoformat(data["expires_at"]),
        nonce=data["nonce"],
        issuer_id=data["issuer_id"],
        tag=data["tag"],
    )


def _principal_record(principal: PrincipalContext) -> dict[str, Any]:
    return {
        "requester": asdict(principal.requester),
        "actor": asdict(principal.actor),
        "service": asdict(principal.service),
        "tenant_id": principal.tenant_id,
        "delegation_chain": [asdict(agent) for agent in principal.delegation_chain],
        "delegation_proofs": [_proof_record(proof) for proof in principal.delegation_proofs],
    }


def _principal_from(data: Mapping[str, Any]) -> PrincipalContext:
    return PrincipalContext(
        requester=PrincipalRef(**data["requester"]),
        actor=PrincipalRef(**data["actor"]),
        service=PrincipalRef(**data["service"]),
        tenant_id=data["tenant_id"],
        delegation_chain=tuple(PrincipalRef(**agent) for agent in data.get("delegation_chain", ())),
        delegation_proofs=tuple(_proof_from(proof) for proof in data.get("delegation_proofs", ())),
    )


@dataclass(frozen=True)
class ExecutionRequest:
    run_id: str
    agent: str
    input: Mapping[str, Any] = field(default_factory=dict)
    principal: PrincipalContext = DEFAULT_PRINCIPAL

    def __post_init__(self) -> None:
        if not self.run_id or SCOPE_SEPARATOR in self.run_id:
            raise BackendError(
                f"{MODULE}: run_id: '{self.run_id}' must be non-empty and contain no "
                f"'{SCOPE_SEPARATOR}'"
            )
        if not isinstance(self.input, dict):
            raise BackendError(f"{MODULE}: input: must be a dict of JSON values")
        snapshot_of(self.input)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "agent": self.agent,
            "input": self.input,
            "principal": _principal_record(self.principal),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ExecutionRequest":
        return cls(
            run_id=data["run_id"],
            agent=data["agent"],
            input=data["input"],
            principal=_principal_from(data["principal"]),
        )

    @property
    def digest(self) -> str:
        return snapshot_of(
            {
                "agent": self.agent,
                "input": self.input,
                "principal": _principal_record(self.principal),
            }
        ).digest


@dataclass(frozen=True)
class ExecutionResult:
    run_id: str
    status: ExecutionStatus
    output: Any = None
    error: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ExecutionStatus):
            raise TypeError(f"{MODULE}: status: must be an ExecutionStatus")
        if self.status is ExecutionStatus.COMPLETED:
            if self.error is not None:
                raise ValueError(f"{MODULE}: error: a completed run has no error")
        elif self.error is None:
            raise ValueError(f"{MODULE}: error: a run that ended {self.status.value} says why")
        if self.status in OUTPUTLESS_STATUSES and self.output is not None:
            raise ValueError(
                f"{MODULE}: output: a run that ended {self.status.value} has no output"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "status": self.status.value,
            "output": self.output,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ExecutionResult":
        return cls(data["run_id"], ExecutionStatus(data["status"]), data["output"], data["error"])


@dataclass(frozen=True)
class EffectEntry:
    state: EffectState
    result_hex: str | None

    @property
    def result(self) -> bytes | None:
        return None if self.result_hex is None else bytes.fromhex(self.result_hex)


@dataclass(frozen=True)
class RunRecord:
    request: ExecutionRequest
    identity: RunIdentity
    state: RunState
    result: ExecutionResult | None = None
    effects: Mapping[str, EffectEntry] = field(default_factory=dict)

    @classmethod
    def started(cls, request: ExecutionRequest, identity: RunIdentity) -> "RunRecord":
        return cls(request, identity, RunState.RUNNING)

    @property
    def run_id(self) -> str:
        return self.request.run_id

    @property
    def request_digest(self) -> str:
        return self.request.digest

    def to_json(self) -> str:
        return canonical_json(
            {
                "request": self.request.to_dict(),
                "identity": self.identity.to_record(),
                "request_digest": self.request_digest,
                "state": self.state.value,
                "result": None if self.result is None else self.result.to_dict(),
                "effects": {
                    effect_id: {"state": entry.state.value, "result_hex": entry.result_hex}
                    for effect_id, entry in self.effects.items()
                },
            },
        )

    @classmethod
    def from_json(cls, text: str) -> "RunRecord":
        data = strict_json(text)
        record = cls(
            request=ExecutionRequest.from_dict(data["request"]),
            identity=RunIdentity.from_record(data["identity"]),
            state=RunState(data["state"]),
            result=None if data["result"] is None else ExecutionResult.from_dict(data["result"]),
            effects={
                effect_id: EffectEntry(EffectState(entry["state"]), entry["result_hex"])
                for effect_id, entry in data["effects"].items()
            },
        )
        if record.request_digest != data["request_digest"]:
            raise BackendError(f"{MODULE}: run record: request digest does not match request")
        return record


class RunStore(Protocol):
    def save(self, record: RunRecord) -> None: ...

    def load(self, run_id: str) -> RunRecord | None: ...

    def running(self) -> tuple[str, ...]: ...


class InMemoryRunStore:
    def __init__(self) -> None:
        self._documents: dict[str, str] = {}

    def save(self, record: RunRecord) -> None:
        self._documents[record.run_id] = record.to_json()

    def load(self, run_id: str) -> RunRecord | None:
        document = self._documents.get(run_id)
        return None if document is None else RunRecord.from_json(document)

    def running(self) -> tuple[str, ...]:
        return tuple(
            run_id
            for run_id, document in self._documents.items()
            if RunRecord.from_json(document).state is RunState.RUNNING
        )

    def raw(self, run_id: str) -> str:
        return self._documents[run_id]


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, AgentFunction] = {}

    def register(self, name: str, agent: AgentFunction) -> None:
        if not name:
            raise BackendError(f"{MODULE}: agent: name must be non-empty")
        if name in self._agents:
            raise BackendError(f"{MODULE}: agent: '{name}' is already registered")
        self._agents[name] = agent

    def get(self, name: str) -> AgentFunction:
        agent = self._agents.get(name)
        if agent is None:
            raise UnknownAgent(f"{MODULE}: agent: '{name}' is not registered")
        return agent


class ExecutionBackend(Protocol):
    @property
    def capabilities(self) -> frozenset[BackendCapability]: ...

    async def run(self, request: ExecutionRequest) -> ExecutionResult: ...

    async def resume(self, run_id: str) -> ExecutionResult: ...


class _TrackingContext(Context):
    def __init__(
        self, runtime: Runtime, identity: RunIdentity, principal: PrincipalContext
    ) -> None:
        super().__init__(runtime, identity, principal)
        self._seen: set[str] = set()
        self.outcomes: dict[str, EffectOutcome] = {}
        self.results_lost: set[str] = set()
        self.unresolved: set[str] = set()
        self.cancelled: set[str] = set()

    @leased
    async def call(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome:
        first_use = effect_id not in self._seen
        self._seen.add(effect_id)
        try:
            outcome = await self._dispatch(resource, action, value, effect_id, first_use)
        except asyncio.CancelledError:
            self.cancelled.add(effect_id)
            raise
        self.outcomes[effect_id] = outcome
        return outcome

    async def _dispatch(
        self, resource: str, action: str, value: Any, effect_id: str, first_use: bool
    ) -> EffectOutcome:
        return await Context.call(self, resource, action, value, effect_id=effect_id)

    @leased
    async def retry(
        self, resource: str, action: str, value: Any, *, effect_id: str
    ) -> EffectOutcome:
        try:
            outcome = await Context.retry(self, resource, action, value, effect_id=effect_id)
        except asyncio.CancelledError:
            self.cancelled.add(effect_id)
            raise
        return self._settled(effect_id, outcome)

    def _settled(self, effect_id: str, outcome: EffectOutcome) -> EffectOutcome:
        self.outcomes[effect_id] = outcome
        return outcome

    def effects_needing_review(self) -> tuple[str, ...]:
        unresolved = [
            effect_id
            for effect_id, outcome in self.outcomes.items()
            if outcome.state in REVIEW_EFFECT_STATES or effect_id in self.results_lost
        ]
        unresolved.extend(sorted(self.unresolved.difference(unresolved)))
        unresolved.extend(sorted(self.cancelled.difference(unresolved)))
        return tuple(unresolved)


@dataclass(frozen=True)
class _AgentRun:
    result: ExecutionResult
    output: Any = None
    failure: str | None = None
    owned: bool = False


def _is_foreign(context: _TrackingContext, output: Any) -> bool:
    if not isinstance(output, ReleaseResult) or output is context.last_release:
        return False
    if output.decision is not ReleaseDecision.RELEASE or output.content is None:
        return True
    return digest_of_bytes(output.content) not in lifecycle_of(context).released


def agent_id_of(agent: AgentFunction, name: str) -> str:
    spec = node_spec_of(agent)
    return name if spec is None else spec.name


async def _drain_run(context: _TrackingContext, closing_seconds: float) -> None:
    lifecycle = lifecycle_of(context)
    if lifecycle.finished:
        return
    lifecycle.begin_closing()
    await lifecycle.drain(closing_seconds)


def _failed_run(
    run_id: str, error: Exception, context: _TrackingContext, *, owned: bool
) -> _AgentRun:
    summary = f"{type(error).__name__}: {error}"
    review = context.effects_needing_review()
    if review:
        summary = (
            f"{summary}; effects with unresolved outcome need human review: {', '.join(review)}"
        )
    status = ExecutionStatus.REVIEW_REQUIRED if review else ExecutionStatus.FAILED
    result = ExecutionResult(run_id, status, None, summary)
    return _AgentRun(result, failure=type(error).__name__, owned=owned)


async def _end_interrupted(
    context: _TrackingContext, error: BaseException, closing_seconds: float, *, owned: bool
) -> None:
    if owned:
        await context._finish(failure_reason(error), closing_seconds, error)


async def _run_agent(
    agent: AgentFunction,
    request: ExecutionRequest,
    context: _TrackingContext,
    closing_seconds: float,
    attributes: Mapping[str, str] | None = None,
) -> _AgentRun:
    run_id = request.run_id
    owned = False
    raw_output: Any = None
    raised: Exception | None = None
    try:
        owned = await context._open_run(attributes)
        raw_output = await agent(context, **request.input)
    except Exception as failure:  # noqa: BLE001 -- the agent failure becomes the run result after draining
        raised = failure
    except BaseException as interrupted:
        await _end_interrupted(context, interrupted, closing_seconds, owned=owned)
        raise
    if owned:
        await _drain_run(context, closing_seconds)
    if raised is not None:
        return _failed_run(run_id, raised, context, owned=owned)
    last_release = context.last_release
    if _is_foreign(context, raw_output):
        result = ExecutionResult(
            run_id,
            ExecutionStatus.FAILED,
            None,
            "agent returned a ReleaseResult that ctx.release did not decide in this run",
        )
        return _AgentRun(result, failure=FOREIGN_RELEASE, owned=owned)
    release = last_release
    if release is not None and release.decision is not ReleaseDecision.RELEASE:
        status = (
            ExecutionStatus.REVIEW_REQUIRED
            if release.decision is ReleaseDecision.HUMAN_REVIEW
            else ExecutionStatus.FAILED
        )
        summary = f"release withheld: {release.decision.value}: {release.reason}"
        return _AgentRun(ExecutionResult(run_id, status, None, summary), release, owned=owned)
    if isinstance(raw_output, ReleaseResult):
        content = raw_output.content
        output = None if content is None else strict_json(content)
        raw_output_for_audit: Any = raw_output
    else:
        try:
            snapshot = snapshot_of(raw_output)
        except UnverifiableValue as error:
            result = ExecutionResult(
                run_id, ExecutionStatus.FAILED, None, f"output is not JSON serializable: {error}"
            )
            return _AgentRun(result, failure=type(error).__name__, owned=owned)
        output = snapshot.value
        released_as_is = release is not None and release.content == snapshot.content
        raw_output_for_audit = release if released_as_is else raw_output
    review = context.effects_needing_review()
    if review:
        result = ExecutionResult(
            run_id,
            ExecutionStatus.REVIEW_REQUIRED,
            output,
            f"effects with unresolved outcome need human review: {', '.join(review)}",
        )
        return _AgentRun(result, raw_output_for_audit, owned=owned)
    return _AgentRun(
        ExecutionResult(run_id, ExecutionStatus.COMPLETED, output),
        raw_output_for_audit,
        owned=owned,
    )


async def _close_run(context: _TrackingContext, run: _AgentRun) -> ExecutionResult:
    if run.owned:
        await context._close_run(run.output, failure=run.failure)
    return run.result


def _agent_context(
    context: _TrackingContext, agent: AgentFunction, request: ExecutionRequest
) -> _TrackingContext:
    return context._for_agent(agent_id_of(agent, request.agent))


class NativeBackend:
    def __init__(
        self,
        runtime: Runtime,
        agents: AgentRegistry,
        *,
        closing_seconds: float = DEFAULT_CLOSING_SECONDS,
    ) -> None:
        self._runtime = runtime
        self._agents = agents
        self._closing_seconds = closing_seconds

    @property
    def capabilities(self) -> frozenset[BackendCapability]:
        return frozenset()

    async def run(self, request: ExecutionRequest) -> ExecutionResult:
        agent = self._agents.get(request.agent)
        identity = claim_run(self._runtime, request.run_id, principal=request.principal)
        try:
            context = _agent_context(
                _TrackingContext(self._runtime, identity, request.principal), agent, request
            )
            run = await _run_agent(agent, request, context, self._closing_seconds)
            return await _close_run(context, run)
        finally:
            unclaim_run(self._runtime, identity)

    async def resume(self, run_id: str) -> ExecutionResult:
        raise UnsupportedOperation(
            f"{MODULE}: resume: native backend keeps no state to resume run '{run_id}'"
        )


def _slot_in(journal: EffectJournal, candidates: Sequence[str]) -> EffectSlot:
    for candidate in candidates[:-1]:
        if journal.state_of(candidate) is not None:
            return effect_slot(journal, candidate)
    return effect_slot(journal, candidates[-1])


class _JournaledContext(_TrackingContext):
    def __init__(
        self,
        runtime: Runtime,
        store: RunStore,
        request: ExecutionRequest,
        identity: RunIdentity,
        prior: Mapping[str, EffectEntry],
    ) -> None:
        super().__init__(runtime, identity, request.principal)
        self._store = store
        self._prior = prior
        self._journal_ids: dict[str, str] = {}

    async def _dispatch(
        self, resource: str, action: str, value: Any, effect_id: str, first_use: bool
    ) -> EffectOutcome:
        generated = isinstance(effect_id, GeneratedEffectId)
        effect_id = accepted_effect_id(CONTEXT_MODULE, effect_id)
        payload = snapshot_of(value)
        operation = self._operation(OperationKind.TOOL_CALL, resource, action, payload)
        await self._refuse_out_of_scope(operation, effect_id)
        effects = self._runtime.effects
        slot = await effects.read_journal(
            partial(_slot_in, candidates=self._journal_candidates(effect_id, generated))
        )
        state = slot.state
        self._journal_ids[effect_id] = slot.next_id if slot.restartable else slot.journal_id
        if state is None or slot.restartable or state in PRE_DISPATCH_STATES or not first_use:
            outcome = await self._started(
                operation,
                effect_id,
                lambda: effects.run(operation, payload, effect_id=slot.base_id),
            )
        else:
            meta = await effects.read_journal(lambda journal: journal.meta_of(slot.journal_id))
            if meta.payload_digest != payload.digest or meta.route != operation.route:
                await self._refuse_changed_intent(operation, effect_id)
            if state is EffectState.FAILED or (
                state is EffectState.UNKNOWN and meta.recovery is RecoveryMode.IDEMPOTENT_KEY
            ):
                outcome = await self._started(
                    operation,
                    effect_id,
                    lambda: effects.retry(operation, payload, effect_id=slot.journal_id),
                )
            elif self._recorded_outside_this_run(effect_id, generated):
                if state in REVIEW_EFFECT_STATES:
                    self.outcomes[effect_id] = EffectOutcome(effect_id, state, None)
                outcome = await self._started(
                    operation,
                    effect_id,
                    lambda: effects.run(operation, payload, effect_id=slot.base_id),
                )
            else:
                outcome = await self._replayed(operation, slot.journal_id, state, effect_id)
        return self._settled(effect_id, outcome)

    def _settled(self, effect_id: str, outcome: EffectOutcome) -> EffectOutcome:
        outcome = replace(outcome, effect_id=effect_id)
        self.outcomes[effect_id] = outcome
        try:
            self._remember(effect_id, outcome)
        except BaseException:
            self.unresolved.add(effect_id)
            raise
        return outcome

    async def _refuse_changed_intent(self, operation: Operation, effect_id: str) -> None:
        async def refuse() -> EffectOutcome:
            raise RetryNotSafe(f"{MODULE}: effect: '{effect_id}' differs from its recorded intent")

        await self._audited_effect(operation, effect_id, refuse)

    async def _started(
        self,
        operation: Operation,
        effect_id: str,
        start: Callable[[], Awaitable[EffectOutcome]],
    ) -> EffectOutcome:
        try:
            return await self._audited_effect(operation, effect_id, start)
        except EffectRecordExists as conflict:
            self._journal_ids[effect_id] = conflict.journal_id
            if conflict.certainty in UNRESOLVED_CERTAINTIES:
                self.unresolved.add(effect_id)
            raise
        except JournalUnavailable as failure:
            if failure.certainty in UNRESOLVED_CERTAINTIES:
                self.unresolved.add(effect_id)
            raise

    async def _replayed(
        self, operation: Operation, journal_id: str, state: EffectState, effect_id: str
    ) -> EffectOutcome:
        self._runtime.observe_replayed_source(operation.route, self._run_id)
        result = None
        if state is EffectState.CONFIRMED:
            entry = self._prior.get(effect_id)
            result = None if entry is None else entry.result
            if result is None:
                self.results_lost.add(effect_id)
        outcome = EffectOutcome(journal_id, state, result)
        await self._audit_effect_outcome(operation, outcome, effect_id, replayed=True)
        return outcome

    def _journal_candidates(self, effect_id: str, generated: bool) -> tuple[str, ...]:
        earlier = f"{self.run_id}{SCOPE_SEPARATOR}{effect_id}"
        if generated:
            return (earlier, effect_id)
        current = f"{effect_id_part(self.run_id)}{SCOPE_SEPARATOR}{effect_id}"
        if earlier == current:
            return (current,)
        if self._earlier_scope_is_another_run():
            return (current, earlier) if effect_id in self._prior else (current,)
        return (earlier, current)

    def _earlier_scope_is_another_run(self) -> bool:
        other = self.run_id.replace(ESCAPED_COLON, ":").replace(ESCAPED_PERCENT, "%")
        if other == self.run_id or effect_id_part(other) != self.run_id:
            return False
        return self._store.load(other) is not None

    def _recorded_outside_this_run(self, effect_id: str, generated: bool) -> bool:
        return (
            generated
            and effect_id.startswith(GLOBAL_EFFECT_PREFIX)
            and effect_id not in self._prior
        )

    def _journal_effect_id(self, effect_id: str) -> str:
        return self._journal_ids.get(effect_id, effect_id)

    def _remember(self, effect_id: str, outcome: EffectOutcome) -> None:
        record = self._store.load(self.run_id)
        if record is None:
            raise BackendError(f"{MODULE}: run: '{self.run_id}' has no stored record")
        entry = EffectEntry(outcome.state, None if outcome.result is None else outcome.result.hex())
        self._store.save(replace(record, effects={**record.effects, effect_id: entry}))


class JournaledBackend:
    def __init__(
        self,
        runtime: Runtime,
        agents: AgentRegistry,
        *,
        journal: EffectJournal,
        store: RunStore,
        require_secure: bool = False,
        closing_seconds: float = DEFAULT_CLOSING_SECONDS,
    ) -> None:
        if require_secure and (
            runtime.posture is not SecurityPosture.SECURE or runtime.security_report().weakened
        ):
            raise BackendError(
                f"{MODULE}: runtime: a secure, unweakened runtime is required "
                f"but the runtime is {runtime.posture} with disabled protections"
            )
        if runtime.effects.journal is not journal:
            raise BackendError(f"{MODULE}: journal: runtime was not built with this journal")
        self._runtime = runtime
        self._agents = agents
        self._journal = journal
        self._store = store
        self._closing_seconds = closing_seconds

    @property
    def capabilities(self) -> frozenset[BackendCapability]:
        return frozenset({BackendCapability.IDEMPOTENT_RUN, BackendCapability.RESUMABLE})

    async def run(self, request: ExecutionRequest) -> ExecutionResult:
        agent = self._agents.get(request.agent)
        existing = self._store.load(request.run_id)
        if existing is None:
            identity = claim_run(self._runtime, request.run_id, principal=request.principal)
            record = RunRecord.started(request, identity)
            try:
                self._store.save(record)
            except BaseException:
                unclaim_run(self._runtime, identity)
                raise
            return await self._execute(agent, record)
        if existing.request_digest != request.digest:
            raise RunConflict(
                f"{MODULE}: run: '{request.run_id}' was started with different content"
            )
        return self._finished_result(existing)

    async def resume(self, run_id: str) -> ExecutionResult:
        record = self._store.load(run_id)
        if record is None:
            raise UnknownRun(f"{MODULE}: resume: '{run_id}' has no stored record")
        if record.state is not RunState.INTERRUPTED:
            return self._finished_result(record)
        agent = self._agents.get(record.request.agent)
        identity = claim_run(
            self._runtime,
            run_id,
            principal=record.request.principal,
            resumes_suspended=True,
            started_at=record.identity.external.started_at,
        )
        restarted = replace(record, identity=identity, state=RunState.RUNNING, result=None)
        try:
            self._store.save(restarted)
        except BaseException:
            unclaim_run(self._runtime, identity)
            raise
        return await self._execute(agent, restarted, resumed_from=record.identity)

    def recover_interrupted(self) -> tuple[str, ...]:
        running = sorted(self._store.running())
        unrecorded: AuditWriteFailed | None = None
        try:
            self._runtime.effects.recover()
        except AuditWriteFailed as failure:
            unrecorded = failure
        return self._interrupted(running, unrecorded)

    async def arecover_interrupted(self) -> tuple[str, ...]:
        running = sorted(self._store.running())
        unrecorded: AuditWriteFailed | None = None
        try:
            await self._runtime.effects.arecover()
        except AuditWriteFailed as failure:
            unrecorded = failure
        return self._interrupted(running, unrecorded)

    def _interrupted(
        self, running: Sequence[str], unrecorded: AuditWriteFailed | None
    ) -> tuple[str, ...]:
        marked: list[str] = []
        for run_id in running:
            record = self._store.load(run_id)
            if record is None or open_runs_of(self._runtime).is_open(record.identity.key):
                continue
            result = ExecutionResult(
                run_id,
                ExecutionStatus.INTERRUPTED,
                None,
                "run ended before completion; resume re-executes the agent from the start",
            )
            self._store.save(replace(record, state=RunState.INTERRUPTED, result=result))
            marked.append(run_id)
        if unrecorded is not None:
            raise unrecorded
        return tuple(marked)

    def _finished_result(self, record: RunRecord) -> ExecutionResult:
        if record.state in FINISHED_STATES and record.result is not None:
            return record.result
        next_step = (
            "call resume"
            if record.state is RunState.INTERRUPTED
            else "call recover_interrupted and then resume"
        )
        raise RunNotFinished(f"{MODULE}: run: '{record.run_id}' is {record.state}; {next_step}")

    async def _execute(
        self, agent: AgentFunction, record: RunRecord, *, resumed_from: RunIdentity | None = None
    ) -> ExecutionResult:
        request = record.request
        try:
            context = _agent_context(
                _JournaledContext(
                    self._runtime,
                    self._store,
                    request,
                    record.identity,
                    record.effects,
                ),
                agent,
                request,
            )
            attributes = (
                None
                if resumed_from is None
                else {"resumed": "true", "resumed_from": resumed_from.trail_text}
            )
            run = await _run_agent(agent, request, context, self._closing_seconds, attributes)
            stored = self._store.load(request.run_id)
            if stored is None:
                raise BackendError(f"{MODULE}: run: '{request.run_id}' has no stored record")
            try:
                result = await _close_run(context, run)
            except AuditWriteFailed:
                unrecorded = ExecutionResult(
                    request.run_id,
                    ExecutionStatus.INTERRUPTED,
                    None,
                    "run end was not recorded; resume re-executes the agent from the start",
                )
                self._store.save(replace(stored, state=RunState.INTERRUPTED, result=unrecorded))
                raise
            self._store.save(replace(stored, state=RunState(result.status.value), result=result))
            return result
        finally:
            unclaim_run(self._runtime, record.identity)


__all__ = [
    "AgentFunction",
    "AgentRegistry",
    "BackendCapability",
    "BackendError",
    "ExecutionBackend",
    "ExecutionRequest",
    "ExecutionResult",
    "ExecutionStatus",
    "InMemoryRunStore",
    "JournaledBackend",
    "NativeBackend",
    "RunConflict",
    "RunNotFinished",
    "RunRecord",
    "RunState",
    "RunStore",
    "UnknownAgent",
    "UnknownRun",
    "UnsupportedOperation",
]
