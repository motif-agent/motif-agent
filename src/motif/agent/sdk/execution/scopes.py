from collections import OrderedDict
from dataclasses import dataclass, field
from types import MappingProxyType

from motif.agent.core.assurance.receipt import Receipt
from motif.agent.core.assurance.release import ReleaseResult

MODULE = "sdk/execution/scopes.py"

AGENT_UNIT_ATTRIBUTES = MappingProxyType({"unit": "agent"})
DEFAULT_SUBJECT_LIMIT = 1024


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


class RecentDigests:
    def __init__(self, limit: int = DEFAULT_SUBJECT_LIMIT) -> None:
        if limit < 1:
            raise ValueError(f"{MODULE}: recent_digests: limit must be at least 1")
        self._limit = limit
        self._digests: OrderedDict[str, None] = OrderedDict()

    def add(self, digest: str) -> None:
        self._digests[digest] = None
        self._digests.move_to_end(digest)
        while len(self._digests) > self._limit:
            self._digests.popitem(last=False)

    def __contains__(self, digest: object) -> bool:
        return digest in self._digests

    def __len__(self) -> int:
        return len(self._digests)


class RecentResults:
    """Release results by identity, so an equal hand-made result is not one of them."""

    def __init__(self, *, limit: int = DEFAULT_SUBJECT_LIMIT) -> None:
        if limit < 1:
            raise ValueError(f"{MODULE}: recent_results: limit must be at least 1")
        self._limit = limit
        self._results: OrderedDict[int, ReleaseResult] = OrderedDict()

    def add(self, result: ReleaseResult) -> None:
        self._results[id(result)] = result
        self._results.move_to_end(id(result))
        while len(self._results) > self._limit:
            self._results.popitem(last=False)

    def __contains__(self, result: object) -> bool:
        return self._results.get(id(result)) is result


@dataclass
class InvocationScope:
    last_release: ReleaseResult | None = None
    stack: tuple[str, ...] = ()
    calls_agents: frozenset[str] | None = None
    delegates_to: frozenset[str] | None = None
    last_subject: str | None = None
    issued: ReceiptShelf = field(default_factory=ReceiptShelf)
    adopted: ReceiptShelf = field(default_factory=ReceiptShelf)
    stale: ReceiptShelf = field(default_factory=ReceiptShelf)
    released: RecentDigests = field(default_factory=RecentDigests)


__all__ = [
    "AGENT_UNIT_ATTRIBUTES",
    "InvocationScope",
    "ReceiptShelf",
    "RecentDigests",
    "RecentResults",
]
