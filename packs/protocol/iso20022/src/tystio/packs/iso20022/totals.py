"""Group header totals (``NbOfTxs``, ``CtrlSum``) against the transactions a message carries."""

from tystio.packs.iso20022.message import initiation, kind, transfer
from tystio.packs.iso20022.message._totals import Discrepancy, Mismatch
from tystio.packs.iso20022.message.initiation import Initiation
from tystio.packs.iso20022.message.transfer import Transfer

MODULE = "packs/iso20022/totals.py"


def reconcile(message: Initiation | Transfer | bytes | str) -> tuple[Discrepancy, ...]:
    """Empty when the totals agree; XML is parsed first and must be pain.001 or pacs.008."""
    if isinstance(message, Initiation | Transfer):
        return message.discrepancies
    found = kind.parse(message).kind
    if found is kind.Kind.INITIATION:
        return initiation.parse(message).discrepancies
    if found is kind.Kind.TRANSFER:
        return transfer.parse(message).discrepancies
    raise ValueError(f"{MODULE}: message: {found.value} has no totals; give pain.001 or pacs.008")


__all__ = ["Discrepancy", "Mismatch", "reconcile"]
