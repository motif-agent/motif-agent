"""pacs.008 FI-to-FI customer credit transfer, read from any supported version."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext

from tystio.agent.contracts import Money
from tystio.packs.iso20022.message import _xml_read as _read
from tystio.packs.iso20022.message._totals import PRECISION, Discrepancy, compared
from tystio.packs.iso20022.message.kind import Kind
from tystio.packs.iso20022.message.party import Account, Agent, Party, Remittance

MODULE = "packs/iso20022/message/transfer.py"


@dataclass(frozen=True)
class SettlementHeader:
    """``total`` is ``TtlIntrBkSttlmAmt``; ``method`` is ``SttlmInf/SttlmMtd``, such as CLRG."""

    message_id: str
    created: datetime
    count: int
    method: str
    control_sum: Decimal | None = None
    total: Money | None = None
    settlement: date | None = None


@dataclass(frozen=True)
class CustomerTransfer:
    """``amount`` is the interbank settlement amount; ``instructed`` is ``InstdAmt``."""

    end_to_end: str
    amount: Money
    debtor: Party
    debtor_agent: Agent
    creditor_agent: Agent
    creditor: Party
    debtor_account: Account | None = None
    creditor_account: Account | None = None
    instruction_id: str | None = None
    transaction_id: str | None = None
    uetr: str | None = None
    settlement: date | None = None
    instructed: Money | None = None
    charges: str | None = None
    remittance: Remittance | None = None


@dataclass(frozen=True)
class Transfer:
    version: str
    header: SettlementHeader
    transfers: tuple[CustomerTransfer, ...]

    @property
    def discrepancies(self) -> tuple[Discrepancy, ...]:
        """``NbOfTxs``, ``CtrlSum`` and ``TtlIntrBkSttlmAmt`` against the settlement amounts."""
        amounts = [transfer.amount for transfer in self.transfers]
        found = compared("GrpHdr", self.header.count, self.header.control_sum, amounts)
        total = self.header.total
        if total is not None:
            with localcontext(prec=PRECISION):
                actual = sum((item.amount for item in amounts), Decimal(0))
            if total.amount != actual or any(item.currency != total.currency for item in amounts):
                found.append(
                    Discrepancy("total_mismatch", "GrpHdr/TtlIntrBkSttlmAmt", total.amount, actual)
                )
        return tuple(found)


def _header(node: _read.Node) -> SettlementHeader:
    return SettlementHeader(
        message_id=_read.required(node, "MsgId"),
        created=_read.timestamp(node.need("CreDtTm")),
        count=_read.count(node.need("NbOfTxs")),
        control_sum=_read.optional(node, "CtrlSum", _read.control_sum),
        total=_read.optional(node, "TtlIntrBkSttlmAmt", _read.money),
        settlement=_read.optional(node, "IntrBkSttlmDt", _read.day),
        method=_read.required(node, "SttlmInf", "SttlmMtd"),
    )


def _transfer(node: _read.Node) -> CustomerTransfer:
    return CustomerTransfer(
        instruction_id=_read.text(node, "PmtId", "InstrId"),
        end_to_end=_read.required(node, "PmtId", "EndToEndId"),
        transaction_id=_read.text(node, "PmtId", "TxId"),
        uetr=_read.text(node, "PmtId", "UETR"),
        amount=_read.money(node.need("IntrBkSttlmAmt")),
        settlement=_read.optional(node, "IntrBkSttlmDt", _read.day),
        instructed=_read.optional(node, "InstdAmt", _read.money),
        charges=_read.text(node, "ChrgBr"),
        debtor=_read.party(node.need("Dbtr")),
        debtor_account=_read.optional(node, "DbtrAcct", _read.account),
        debtor_agent=_read.agent(node.need("DbtrAgt")),
        creditor_agent=_read.agent(node.need("CdtrAgt")),
        creditor=_read.party(node.need("Cdtr")),
        creditor_account=_read.optional(node, "CdtrAcct", _read.account),
        remittance=_read.optional(node, "RmtInf", _read.remittance),
    )


def parse(data: bytes | str) -> Transfer:
    """Fields outside the model are ignored; the message is not validated against its XSD."""
    body, version = _read.document(data, Kind.TRANSFER)
    transfers = tuple(_transfer(node) for node in body.all("CdtTrfTxInf"))
    if not transfers:
        raise ValueError(f"{MODULE}: {body.path}/CdtTrfTxInf: missing")
    return Transfer(version, _header(body.need("GrpHdr")), transfers)


__all__ = ["CustomerTransfer", "SettlementHeader", "Transfer", "parse"]
