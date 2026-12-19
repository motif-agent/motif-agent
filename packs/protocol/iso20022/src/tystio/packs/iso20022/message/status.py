"""pain.002 customer payment status report, read from any supported version."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from tystio.agent.contracts import Money
from tystio.packs.iso20022.message import _xml_read as _read
from tystio.packs.iso20022.message.kind import Kind

MODULE = "packs/iso20022/message/status.py"


@dataclass(frozen=True)
class Reason:
    """``code`` is an external reason code such as AC01; ``proprietary`` a bank's own."""

    code: str | None = None
    proprietary: str | None = None
    information: tuple[str, ...] = ()


@dataclass(frozen=True)
class TransactionStatus:
    """``status`` is an external status code such as ACSC or RJCT; ``amount`` is the original."""

    end_to_end: str | None = None
    instruction_id: str | None = None
    status: str | None = None
    reasons: tuple[Reason, ...] = ()
    amount: Money | None = None


@dataclass(frozen=True)
class PaymentStatus:
    payment_id: str
    status: str | None = None
    reasons: tuple[Reason, ...] = ()
    transactions: tuple[TransactionStatus, ...] = ()


@dataclass(frozen=True)
class StatusReport:
    """``original_kind`` is the reported message's name, such as ``pain.001.001.09``."""

    version: str
    message_id: str
    created: datetime
    original_message_id: str
    original_kind: str
    original_count: int | None = None
    original_sum: Decimal | None = None
    status: str | None = None
    reasons: tuple[Reason, ...] = ()
    payments: tuple[PaymentStatus, ...] = ()


def _reasons(node: _read.Node) -> tuple[Reason, ...]:
    return tuple(
        Reason(
            code=_read.text(item, "Rsn", "Cd"),
            proprietary=_read.text(item, "Rsn", "Prtry"),
            information=tuple(line.text for line in item.all("AddtlInf")),
        )
        for item in node.all("StsRsnInf")
    )


def _original_amount(node: _read.Node) -> Money | None:
    amount = node.at("OrgnlTxRef", "Amt", "InstdAmt")
    return None if amount is None else _read.money(amount)


def _transaction(node: _read.Node) -> TransactionStatus:
    return TransactionStatus(
        instruction_id=_read.text(node, "OrgnlInstrId"),
        end_to_end=_read.text(node, "OrgnlEndToEndId"),
        status=_read.text(node, "TxSts"),
        reasons=_reasons(node),
        amount=_original_amount(node),
    )


def _payment(node: _read.Node) -> PaymentStatus:
    return PaymentStatus(
        payment_id=_read.required(node, "OrgnlPmtInfId"),
        status=_read.text(node, "PmtInfSts"),
        reasons=_reasons(node),
        transactions=tuple(_transaction(item) for item in node.all("TxInfAndSts")),
    )


def parse(data: bytes | str) -> StatusReport:
    """Fields outside the model are ignored; the message is not validated against its XSD."""
    body, version = _read.document(data, Kind.STATUS)
    header = body.need("GrpHdr")
    original = body.need("OrgnlGrpInfAndSts")
    return StatusReport(
        version=version,
        message_id=_read.required(header, "MsgId"),
        created=_read.timestamp(header.need("CreDtTm")),
        original_message_id=_read.required(original, "OrgnlMsgId"),
        original_kind=_read.required(original, "OrgnlMsgNmId"),
        original_count=_read.optional(original, "OrgnlNbOfTxs", _read.count),
        original_sum=_read.optional(original, "OrgnlCtrlSum", _read.control_sum),
        status=_read.text(original, "GrpSts"),
        reasons=_reasons(original),
        payments=tuple(_payment(item) for item in body.all("OrgnlPmtInfAndSts")),
    )


__all__ = ["PaymentStatus", "Reason", "StatusReport", "TransactionStatus", "parse"]
