"""pain.001 customer credit transfer initiation: read any supported version, write 03 and 09."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from xml.etree.ElementTree import Element

from tystio.agent.contracts import Money
from tystio.packs.iso20022.message import _xml_read as _read
from tystio.packs.iso20022.message import _xml_write as _write
from tystio.packs.iso20022.message._totals import Discrepancy, compared
from tystio.packs.iso20022.message.kind import VERSIONS, Kind
from tystio.packs.iso20022.message.party import Account, Agent, Party, Remittance

MODULE = "packs/iso20022/message/initiation.py"
WRITTEN = ("pain.001.001.03", "pain.001.001.09")
LEGACY = "pain.001.001.03"


@dataclass(frozen=True)
class GroupHeader:
    message_id: str
    created: datetime
    count: int
    initiator: Party
    control_sum: Decimal | None = None


@dataclass(frozen=True)
class CreditTransfer:
    """``end_to_end`` is ``EndToEndId``; ``amount`` is the instructed amount."""

    end_to_end: str
    amount: Money
    creditor: Party
    creditor_account: Account | None = None
    creditor_agent: Agent | None = None
    instruction_id: str | None = None
    remittance: Remittance | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Money):
            raise ValueError(f"{MODULE}: amount: must be a Money")


@dataclass(frozen=True)
class PaymentBatch:
    """``execution`` is a datetime when the message gives a time (``ReqdExctnDt/DtTm``)."""

    payment_id: str
    execution: date
    debtor: Party
    debtor_account: Account
    debtor_agent: Agent
    transfers: tuple[CreditTransfer, ...]
    method: str = "TRF"
    count: int | None = None
    control_sum: Decimal | None = None
    charges: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.transfers, tuple) or not self.transfers:
            raise ValueError(f"{MODULE}: transfers: must be a non-empty tuple")


@dataclass(frozen=True)
class Initiation:
    version: str
    header: GroupHeader
    payments: tuple[PaymentBatch, ...]

    def __post_init__(self) -> None:
        if self.version not in VERSIONS[Kind.INITIATION]:
            raise ValueError(
                f"{MODULE}: version: {self.version!r} must be one of "
                f"{list(VERSIONS[Kind.INITIATION])}"
            )
        if not isinstance(self.payments, tuple) or not self.payments:
            raise ValueError(f"{MODULE}: payments: must be a non-empty tuple")

    @property
    def discrepancies(self) -> tuple[Discrepancy, ...]:
        """Declared ``NbOfTxs`` and ``CtrlSum`` against the transfers, message then batches."""
        amounts = [transfer.amount for batch in self.payments for transfer in batch.transfers]
        found = compared("GrpHdr", self.header.count, self.header.control_sum, amounts)
        for index, batch in enumerate(self.payments):
            found += compared(
                f"PmtInf[{index}]",
                batch.count,
                batch.control_sum,
                [transfer.amount for transfer in batch.transfers],
            )
        return tuple(found)


def _header(node: _read.Node) -> GroupHeader:
    return GroupHeader(
        message_id=_read.required(node, "MsgId"),
        created=_read.timestamp(node.need("CreDtTm")),
        count=_read.count(node.need("NbOfTxs")),
        control_sum=_read.optional(node, "CtrlSum", _read.control_sum),
        initiator=_read.party(node.need("InitgPty")),
    )


def _transfer(node: _read.Node) -> CreditTransfer:
    return CreditTransfer(
        end_to_end=_read.required(node, "PmtId", "EndToEndId"),
        instruction_id=_read.text(node, "PmtId", "InstrId"),
        amount=_read.money(node.need("Amt").need("InstdAmt")),
        creditor_agent=_read.optional(node, "CdtrAgt", _read.agent),
        creditor=_read.party(node.need("Cdtr")),
        creditor_account=_read.optional(node, "CdtrAcct", _read.account),
        remittance=_read.optional(node, "RmtInf", _read.remittance),
    )


def _batch(node: _read.Node) -> PaymentBatch:
    transfers = tuple(_transfer(item) for item in node.all("CdtTrfTxInf"))
    if not transfers:
        raise ValueError(f"{MODULE}: {node.path}/CdtTrfTxInf: missing")
    return PaymentBatch(
        payment_id=_read.required(node, "PmtInfId"),
        method=_read.required(node, "PmtMtd"),
        count=_read.optional(node, "NbOfTxs", _read.count),
        control_sum=_read.optional(node, "CtrlSum", _read.control_sum),
        execution=_read.moment(node.need("ReqdExctnDt")),
        debtor=_read.party(node.need("Dbtr")),
        debtor_account=_read.account(node.need("DbtrAcct")),
        debtor_agent=_read.agent(node.need("DbtrAgt")),
        charges=_read.text(node, "ChrgBr"),
        transfers=transfers,
    )


def parse(data: bytes | str) -> Initiation:
    """Fields outside the model are ignored; the message is not validated against its XSD."""
    body, version = _read.document(data, Kind.INITIATION)
    payments = tuple(_batch(node) for node in body.all("PmtInf"))
    if not payments:
        raise ValueError(f"{MODULE}: {body.path}/PmtInf: missing")
    return Initiation(version, _header(body.need("GrpHdr")), payments)


def _write_transfer(parent: Element, transfer: CreditTransfer, *, legacy: bool) -> None:
    item = _write.child(parent, "CdtTrfTxInf")
    identity = _write.child(item, "PmtId")
    _write.add(identity, "InstrId", _write.identifier("InstrId", transfer.instruction_id))
    _write.add(identity, "EndToEndId", _write.identifier("EndToEndId", transfer.end_to_end))
    _write.money(_write.child(item, "Amt"), "InstdAmt", transfer.amount)
    _write.agent(item, "CdtrAgt", transfer.creditor_agent, legacy=legacy)
    _write.party(item, "Cdtr", transfer.creditor, legacy=legacy)
    _write.account(item, "CdtrAcct", transfer.creditor_account)
    _write.remittance(item, transfer.remittance)


def _write_batch(parent: Element, batch: PaymentBatch, *, legacy: bool) -> None:
    node = _write.child(parent, "PmtInf")
    _write.add(node, "PmtInfId", _write.identifier("PmtInfId", batch.payment_id))
    _write.add(node, "PmtMtd", _write.code("PmtMtd", batch.method))
    _write.add(node, "NbOfTxs", None if batch.count is None else str(batch.count))
    _write.add(node, "CtrlSum", _write.decimal(batch.control_sum))
    _write.moment(node, "ReqdExctnDt", batch.execution, legacy=legacy)
    _write.party(node, "Dbtr", batch.debtor, legacy=legacy)
    _write.account(node, "DbtrAcct", batch.debtor_account)
    _write.agent(node, "DbtrAgt", batch.debtor_agent, legacy=legacy)
    _write.add(node, "ChrgBr", _write.code("ChrgBr", batch.charges))
    for transfer in batch.transfers:
        _write_transfer(node, transfer, legacy=legacy)


def encode(message: Initiation) -> bytes:
    """UTF-8 XML; refuses unreconciled totals, text XML 1.0 forbids, bad IBAN, BIC, LEI, amounts."""
    if message.version not in WRITTEN:
        raise ValueError(f"{MODULE}: version: writes only {list(WRITTEN)}, not {message.version}")
    if message.discrepancies:
        first = message.discrepancies[0]
        raise ValueError(
            f"{MODULE}: {first.target}: declares {first.declared} but the transfers give "
            f"{first.actual}"
        )
    legacy = message.version == LEGACY
    document, body = _write.document(message.version, "CstmrCdtTrfInitn")
    header = _write.child(body, "GrpHdr")
    _write.add(header, "MsgId", _write.identifier("MsgId", message.header.message_id))
    _write.add(header, "CreDtTm", _write.timestamp(message.header.created))
    _write.add(header, "NbOfTxs", str(message.header.count))
    _write.add(header, "CtrlSum", _write.decimal(message.header.control_sum))
    _write.party(header, "InitgPty", message.header.initiator, legacy=legacy)
    for batch in message.payments:
        _write_batch(body, batch, legacy=legacy)
    return _write.serialized(document)


__all__ = ["CreditTransfer", "GroupHeader", "Initiation", "PaymentBatch", "encode", "parse"]
