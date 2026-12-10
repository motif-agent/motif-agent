from enum import StrEnum
from typing import Protocol


class EvidenceStatus(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    REVOKED = "revoked"
    SUPERSEDED = "superseded"
    UNREGISTERED = "unregistered"


class EvidenceView(Protocol):
    def status_of(self, digest: str) -> EvidenceStatus: ...


__all__ = ["EvidenceStatus", "EvidenceView"]
