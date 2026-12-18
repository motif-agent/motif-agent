import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Self

from motif.agent._internal.runtime.runs.run_identity import RunIdentity
from motif.agent.kernel.digest import Snapshot, digest_of_bytes
from motif.agent.kernel.effects.ids import EffectIds
from motif.agent.kernel.principal import PrincipalContext
from motif.agent.kernel.receipts import Receipt
from motif.agent.kernel.release import ReleaseDecision, ReleaseResult
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.execution.lifecycle import RunLifecycle

MODULE = "sdk/execution/scopes.py"

AGENT_UNIT_ATTRIBUTES = MappingProxyType({"unit": "agent"})
ENTRY_ATTRIBUTE = "entry"
PROFILE_ATTRIBUTE = "profile"
RUN_SPAN = "run"
AGENT_CALL_SPAN = "agent call"
DEFAULT_MAX_RELEASE_RECORDS = 65536


class ReceiptShelf:
    def __init__(self) -> None:
        self._subjects: dict[str, dict[str, Receipt]] = {}

    def add(self, receipt: Receipt) -> None:
        self._subjects.setdefault(receipt.subject_digest, {})[receipt.tag] = receipt

    def about(self, subject_digest: str) -> list[Receipt]:
        held = self._subjects.get(subject_digest)
        return [] if held is None else list(held.values())

    def discard(self, receipt: Receipt) -> None:
        held = self._subjects.get(receipt.subject_digest)
        if held is None:
            return
        held.pop(receipt.tag, None)
        if not held:
            del self._subjects[receipt.subject_digest]


class ReleaseHistoryFull(SdkError): ...


class ReleaseLedger:
    """What one run or agent call decided in ``ctx.release``, and the latest decision."""

    # Why: nothing is dropped while the scope lives, so an agent can return any result its scope
    # decided. A repeated release adds nothing and an equal withheld result is the one already
    # held, so only distinct decisions count toward the limit; past it require_room refuses.

    def __init__(self, limit: int = DEFAULT_MAX_RELEASE_RECORDS) -> None:
        self._limit = limit
        self._released: dict[str, tuple[Snapshot, ...]] = {}
        self._withheld: dict[ReleaseResult, ReleaseResult] = {}
        self.last: ReleaseResult | None = None

    def __len__(self) -> int:
        return len(self._released) + len(self._withheld)

    def require_room(self, span: str) -> None:
        if len(self) >= self._limit:
            raise ReleaseHistoryFull(
                f"{MODULE}: release: this {span} already decided {self._limit} distinct "
                "results; raise RuntimeLimits.max_release_records or split the work into runs"
            )

    def record_released(self, digest: str, evidence: tuple[Snapshot, ...]) -> None:
        self._released[digest] = evidence

    def has_released(self, digest: str) -> bool:
        return digest in self._released

    def evidence_of(self, digest: str) -> tuple[Snapshot, ...]:
        """The evidence the latest release of ``digest`` was judged with."""
        return self._released.get(digest, ())

    def record_withheld(self, result: ReleaseResult) -> ReleaseResult:
        # Why: an equal result decided earlier is returned instead, so a repeat holds nothing new
        # and the identity check in has_withheld still refuses a copy made outside the run.
        return self._withheld.setdefault(result, result)

    def has_withheld(self, result: ReleaseResult) -> bool:
        return self._withheld.get(result) is result

    def decided(self, result: ReleaseResult) -> bool:
        """Whether this scope released the result's content, or withheld this very result."""
        if result.decision is not ReleaseDecision.RELEASE:
            return result.content is None and self.has_withheld(result)
        return result.content is not None and self.has_released(digest_of_bytes(result.content))


@dataclass
class InvocationScope:
    stack: tuple[str, ...] = ()
    calls_agents: frozenset[str] | None = None
    delegates_to: frozenset[str] | None = None
    last_subject: str | None = None
    issued: ReceiptShelf = field(default_factory=ReceiptShelf)
    adopted: ReceiptShelf = field(default_factory=ReceiptShelf)
    stale: ReceiptShelf = field(default_factory=ReceiptShelf)
    releases: ReleaseLedger = field(kw_only=True)
    held: list[Receipt] = field(default_factory=list, kw_only=True)

    @classmethod
    def opened(
        cls,
        max_release_records: int,
        *,
        stack: tuple[str, ...] = (),
        calls_agents: frozenset[str] | None = None,
        delegates_to: frozenset[str] | None = None,
        held: Sequence[Receipt] = (),
    ) -> Self:
        return cls(
            stack=stack,
            calls_agents=calls_agents,
            delegates_to=delegates_to,
            releases=ReleaseLedger(max_release_records),
            held=list(held),
        )


@dataclass
class Delegations:
    """How deep one run sits in a delegation chain and how many child run ids it issued."""

    depth: int = 0
    issued: int = 0

    def next_child_number(self) -> int:
        self.issued += 1
        return self.issued

    def nest_under(self, parent: "Delegations") -> None:
        self.depth = parent.depth + 1


@dataclass
class RunAudit:
    started: bool = False
    opening: asyncio.Lock = field(default_factory=asyncio.Lock)


class RunScope:
    """The state one run owns; every context derived within the run shares this one object."""

    def __init__(
        self,
        identity: RunIdentity,
        principal: PrincipalContext,
        *,
        max_release_records: int,
    ) -> None:
        self.identity = identity
        self.principal = principal
        self.entry: str | None = None
        self.audit = RunAudit()
        self.lifecycle = RunLifecycle(identity.external.external_id)
        self.effect_ids: dict[str, EffectIds] = {}
        self.releases = ReleaseLedger(max_release_records)
        self.delegations = Delegations()
        self.effects_reached: set[str] = set()

    @property
    def key(self) -> str:
        return self.identity.key


__all__ = [
    "AGENT_CALL_SPAN",
    "AGENT_UNIT_ATTRIBUTES",
    "ENTRY_ATTRIBUTE",
    "PROFILE_ATTRIBUTE",
    "RUN_SPAN",
    "DEFAULT_MAX_RELEASE_RECORDS",
    "Delegations",
    "InvocationScope",
    "ReceiptShelf",
    "ReleaseHistoryFull",
    "ReleaseLedger",
    "RunAudit",
    "RunScope",
]
