from motif.agent.ext.storage.chainlog import AnchorFault, ChainErrors, ChainLogPolicy


class PersistenceError(Exception): ...


class JournalCorrupt(PersistenceError): ...


class JournalLocked(PersistenceError): ...


class JournalClosed(PersistenceError): ...


class AnchorViolation(PersistenceError): ...


class TailTruncated(AnchorViolation): ...


class AnchorMismatch(AnchorViolation): ...


class AnchorMissing(AnchorViolation): ...


class TailUnauthenticated(AnchorViolation): ...


class AnchorCorrupt(AnchorViolation): ...


class AnchorRegression(AnchorViolation): ...


def persistence_anchor_fault(fault: AnchorFault, message: str) -> Exception:
    kinds: dict[AnchorFault, type[AnchorViolation]] = {
        AnchorFault.TRUNCATED: TailTruncated,
        AnchorFault.MISMATCH: AnchorMismatch,
        AnchorFault.AHEAD: AnchorMismatch,
        AnchorFault.MISSING: AnchorMissing,
        AnchorFault.UNAUTHENTICATED: TailUnauthenticated,
    }
    return kinds[fault](message)


PERSISTENCE_ERRORS = ChainErrors(
    corrupt=JournalCorrupt,
    locked=JournalLocked,
    closed=JournalClosed,
    anchor_fault=persistence_anchor_fault,
)
PERSISTENCE_POLICY = ChainLogPolicy(
    max_records_ahead_of_anchor=1,
    adopt_unanchored_records=True,
    catch_up_anchor_on_open=True,
)


__all__ = [
    "PERSISTENCE_ERRORS",
    "PERSISTENCE_POLICY",
    "AnchorCorrupt",
    "AnchorMismatch",
    "AnchorMissing",
    "AnchorRegression",
    "AnchorViolation",
    "JournalClosed",
    "JournalCorrupt",
    "JournalLocked",
    "PersistenceError",
    "TailTruncated",
    "TailUnauthenticated",
    "persistence_anchor_fault",
]
