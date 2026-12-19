"""camt.053 bank-to-customer statement: balances and entries, read from any supported version."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from tystio.agent.contracts import Money
from tystio.packs.iso20022.message import _xml_read as _read
from tystio.packs.iso20022.message.kind import Kind
from tystio.packs.iso20022.message.party import Account, Remittance

MODULE = "packs/iso20022/message/statement.py"
TRUE = ("true", "1")
FLAGS = (*TRUE, "false", "0")


class Direction(StrEnum):
    CREDIT = "CRDT"
    DEBIT = "DBIT"


def _signed(money: Money, direction: Direction) -> Decimal:
    return money.amount if direction is Direction.CREDIT else Decimal(0) - money.amount


@dataclass(frozen=True)
class Balance:
    """``kind`` is the balance type code, such as OPBD (opening) or CLBD (closing)."""

    kind: str
    amount: Money
    direction: Direction
    day: date

    @property
    def signed(self) -> Decimal:
        """The amount, negative for a debit balance."""
        return _signed(self.amount, self.direction)


@dataclass(frozen=True)
class EntryDetail:
    """``debtor`` and ``creditor`` are the related parties' names."""

    end_to_end: str | None = None
    amount: Money | None = None
    debtor: str | None = None
    creditor: str | None = None
    debtor_account: Account | None = None
    creditor_account: Account | None = None
    remittance: Remittance | None = None


@dataclass(frozen=True)
class Entry:
    """``status`` is the entry status code, such as BOOK or PDNG."""

    amount: Money
    direction: Direction
    status: str
    booking: date | None = None
    value: date | None = None
    reversal: bool = False
    reference: str | None = None
    servicer_reference: str | None = None
    details: tuple[EntryDetail, ...] = ()

    @property
    def signed(self) -> Decimal:
        """The amount, negative for a debit."""
        return _signed(self.amount, self.direction)


@dataclass(frozen=True)
class AccountStatement:
    """``start`` and ``end`` are the period (``FrToDt``) when the statement gives one."""

    statement_id: str
    account: Account
    balances: tuple[Balance, ...] = ()
    entries: tuple[Entry, ...] = ()
    sequence: int | None = None
    created: datetime | None = None
    start: datetime | None = None
    end: datetime | None = None


@dataclass(frozen=True)
class Statement:
    version: str
    message_id: str
    created: datetime
    statements: tuple[AccountStatement, ...]


def _direction(node: _read.Node) -> Direction:
    value = node.text
    for direction in Direction:
        if direction.value == value:
            return direction
    raise ValueError(f"{MODULE}: {node.path}: {value!r} must be CRDT or DBIT")


def _flag(node: _read.Node) -> bool:
    value = node.text
    if value not in FLAGS:
        raise ValueError(f"{MODULE}: {node.path}: {value!r} must be true or false")
    return value in TRUE


def _code(node: _read.Node) -> str:
    """A plain code, or the ``Cd`` or ``Prtry`` of a choice as in newer versions."""
    for name in ("Cd", "Prtry"):
        if (found := node.child(name)) is not None:
            return found.text
    return node.text


def _balance(node: _read.Node) -> Balance:
    kind = node.need("Tp").need("CdOrPrtry")
    return Balance(
        kind=_code(kind),
        amount=_read.money(node.need("Amt")),
        direction=_direction(node.need("CdtDbtInd")),
        day=_read.moment(node.need("Dt")),
    )


def _name(parties: _read.Node | None, role: str) -> str | None:
    party = None if parties is None else parties.child(role)
    if party is None:
        return None
    holder = party.child("Pty")
    return _read.text(party if holder is None else holder, "Nm")


def _detail(node: _read.Node) -> EntryDetail:
    parties = node.child("RltdPties")
    return EntryDetail(
        end_to_end=_read.text(node, "Refs", "EndToEndId"),
        amount=_read.optional(node, "Amt", _read.money),
        debtor=_name(parties, "Dbtr"),
        creditor=_name(parties, "Cdtr"),
        debtor_account=None
        if parties is None
        else _read.optional(parties, "DbtrAcct", _read.account),
        creditor_account=None
        if parties is None
        else _read.optional(parties, "CdtrAcct", _read.account),
        remittance=_read.optional(node, "RmtInf", _read.remittance),
    )


def _entry(node: _read.Node) -> Entry:
    return Entry(
        reference=_read.text(node, "NtryRef"),
        amount=_read.money(node.need("Amt")),
        direction=_direction(node.need("CdtDbtInd")),
        reversal=bool(_read.optional(node, "RvslInd", _flag)),
        status=_code(node.need("Sts")),
        booking=_read.optional(node, "BookgDt", _read.moment),
        value=_read.optional(node, "ValDt", _read.moment),
        servicer_reference=_read.text(node, "AcctSvcrRef"),
        details=tuple(
            _detail(detail) for details in node.all("NtryDtls") for detail in details.all("TxDtls")
        ),
    )


def _statement(node: _read.Node) -> AccountStatement:
    period = node.child("FrToDt")
    return AccountStatement(
        statement_id=_read.required(node, "Id"),
        sequence=_read.optional(node, "ElctrncSeqNb", _read.count),
        created=_read.optional(node, "CreDtTm", _read.timestamp),
        start=None if period is None else _read.timestamp(period.need("FrDtTm")),
        end=None if period is None else _read.timestamp(period.need("ToDtTm")),
        account=_read.account(node.need("Acct")),
        balances=tuple(_balance(item) for item in node.all("Bal")),
        entries=tuple(_entry(item) for item in node.all("Ntry")),
    )


def parse(data: bytes | str) -> Statement:
    """Fields outside the model are ignored; the message is not validated against its XSD."""
    body, version = _read.document(data, Kind.STATEMENT)
    header = body.need("GrpHdr")
    statements = tuple(_statement(node) for node in body.all("Stmt"))
    if not statements:
        raise ValueError(f"{MODULE}: {body.path}/Stmt: missing")
    return Statement(
        version=version,
        message_id=_read.required(header, "MsgId"),
        created=_read.timestamp(header.need("CreDtTm")),
        statements=statements,
    )


__all__ = [
    "AccountStatement",
    "Balance",
    "Direction",
    "Entry",
    "EntryDetail",
    "Statement",
    "parse",
]
