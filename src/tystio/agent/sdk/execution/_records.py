"""Run requests, results and records, and the store and backend contracts they move through."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from tystio.agent._internal.runtime.runs.run_identity import RunIdentity
from tystio.agent.kernel.checks import is_nonempty_text, require_nonempty_text
from tystio.agent.kernel.digest import Snapshot, canonical_json, snapshot_of, strict_json
from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.kernel.permission_value import Permission, permissions_to_json
from tystio.agent.kernel.principal import PrincipalContext, PrincipalRef, SignedDelegation
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.execution.runs import DEFAULT_PRINCIPAL

AgentFunction = Callable[..., Awaitable[Any]]


MODULE = "sdk/execution/_records.py"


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
SCOPE_SEPARATOR = "/"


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
    _recorded_input: Snapshot = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not is_nonempty_text(self.run_id) or SCOPE_SEPARATOR in self.run_id:
            raise BackendError(
                f"{MODULE}: run_id: '{self.run_id}' must be non-empty and contain no "
                f"'{SCOPE_SEPARATOR}'"
            )
        require_nonempty_text(MODULE, "agent", self.agent, error=BackendError)
        if not isinstance(self.input, dict):
            raise BackendError(f"{MODULE}: input: must be a dict of JSON values")
        recorded = snapshot_of(self.input)
        object.__setattr__(self, "_recorded_input", recorded)
        object.__setattr__(self, "input", recorded.value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "agent": self.agent,
            "input": self._recorded_input.value,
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
                "input": self._recorded_input.value,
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
        require_nonempty_text(MODULE, "run_id", self.run_id)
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": self.request.to_dict(),
            "identity": self.identity.to_record(),
            "request_digest": self.request_digest,
            "state": self.state.value,
            "result": None if self.result is None else self.result.to_dict(),
            "effects": {
                effect_id: {"state": entry.state.value, "result_hex": entry.result_hex}
                for effect_id, entry in self.effects.items()
            },
        }

    def to_json(self) -> str:
        return canonical_json(self.to_dict())

    @classmethod
    def from_json(cls, text: str) -> "RunRecord":
        return cls.from_dict(strict_json(text))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RunRecord":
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


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, AgentFunction] = {}

    def register(self, name: str, agent: AgentFunction) -> None:
        require_nonempty_text(MODULE, "agent", name, error=BackendError)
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
