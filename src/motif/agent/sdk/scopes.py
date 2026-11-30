from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass, field

from motif.agent.core.receipt import Receipt
from motif.agent.core.release import ReleaseResult

AGENT_UNIT_ATTRIBUTES = {"unit": "agent"}
SUBJECT_LIMIT = 1024


class ReceiptShelf:
    def __init__(self, limit: int = SUBJECT_LIMIT) -> None:
        if limit < 1:
            raise ValueError("sdk/scopes.py: receipt_shelf: limit must be at least 1")
        self._limit = limit
        self._subjects: OrderedDict[str, dict[str, Receipt]] = OrderedDict()

    def add(self, receipt: Receipt) -> None:
        held = self._subjects.get(receipt.subject_digest)
        if held is None:
            held = self._subjects[receipt.subject_digest] = {}
            while len(self._subjects) > self._limit:
                self._subjects.popitem(last=False)
        else:
            self._subjects.move_to_end(receipt.subject_digest)
        held[receipt.tag] = receipt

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

    def __iter__(self) -> Iterator[Receipt]:
        return iter([r for held in self._subjects.values() for r in held.values()])

    def __len__(self) -> int:
        return sum(len(held) for held in self._subjects.values())


class RecentDigests:
    def __init__(self, limit: int = SUBJECT_LIMIT) -> None:
        if limit < 1:
            raise ValueError("sdk/scopes.py: recent_digests: limit must be at least 1")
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
