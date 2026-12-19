import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from xml.etree.ElementTree import Element

from tystio.agent.contracts import Money
from tystio.packs.iso20022 import _xml
from tystio.packs.iso20022.message import kind
from tystio.packs.iso20022.message.party import Account, Agent, Party, Remittance

MODULE = "packs/iso20022/message/_xml_read.py"
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
    r"(?:Z|[+-][0-9]{2}:[0-9]{2})?"
)
AMOUNT = re.compile(r"(?P<whole>[0-9]{1,18})(?:\.(?P<fraction>[0-9]{1,5}))?")
MAX_DIGITS = 18
DECIMAL = re.compile(r"[+-]?(?=\.?[0-9])(?P<whole>[0-9]*)(?:\.(?P<fraction>[0-9]*))?")
MAX_DECIMAL_PLACES = 17
COUNT = re.compile(r"[0-9]{1,15}")
CURRENCY = re.compile(r"[A-Z]{3}")


@dataclass(frozen=True)
class Node:
    element: Element
    space: str
    path: str

    def all(self, name: str) -> tuple["Node", ...]:
        tag = f"{{{self.space}}}{name}"
        found = [child for child in self.element if child.tag == tag]
        return tuple(
            Node(child, self.space, f"{self.path}/{name}[{index}]")
            for index, child in enumerate(found)
        )

    def child(self, name: str) -> "Node | None":
        tag = f"{{{self.space}}}{name}"
        found = [child for child in self.element if child.tag == tag]
        if len(found) > 1:
            raise ValueError(f"{MODULE}: {self.path}/{name}: appears more than once")
        return Node(found[0], self.space, f"{self.path}/{name}") if found else None

    def need(self, name: str) -> "Node":
        found = self.child(name)
        if found is None:
            raise ValueError(f"{MODULE}: {self.path}/{name}: missing")
        return found

    def at(self, *names: str) -> "Node | None":
        node: Node | None = self
        for name in names:
            node = None if node is None else node.child(name)
        return node

    @property
    def text(self) -> str:
        value = (self.element.text or "").strip()
        if not value:
            raise ValueError(f"{MODULE}: {self.path}: is empty")
        return value

    def attribute(self, name: str) -> str:
        value = self.element.get(name)
        if value is None:
            raise ValueError(f"{MODULE}: {self.path}: the {name} attribute is missing")
        return value


def document(data: bytes | str, expected: kind.Kind) -> tuple[Node, str]:
    root = _xml.read(data)
    found = kind.typed(root)
    if found.kind is not expected:
        raise ValueError(f"{MODULE}: data: {found.version} is not a {expected.value} message")
    name = kind.ROOTS[expected]
    body = Node(root, found.namespace, "Document").need(name)
    return Node(body.element, body.space, name), found.version


def text(node: Node, *names: str) -> str | None:
    found = node.at(*names)
    return None if found is None else found.text


def required(node: Node, *names: str) -> str:
    found: Node = node
    for name in names:
        found = found.need(name)
    return found.text


def timestamp(node: Node) -> datetime:
    value = node.text
    if not TIMESTAMP.fullmatch(value):
        raise ValueError(f"{MODULE}: {node.path}: {value!r} is not an ISO date and time")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{MODULE}: {node.path}: {value!r} is not a real date and time") from None


def day(node: Node) -> date:
    value = node.text
    if not DATE.fullmatch(value):
        raise ValueError(f"{MODULE}: {node.path}: {value!r} is not an ISO date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{MODULE}: {node.path}: {value!r} is not a real date") from None


def moment(node: Node) -> date:
    """A ``Dt`` or ``DtTm`` choice, or a bare date as in older versions."""
    if (found := node.child("Dt")) is not None:
        return day(found)
    if (found := node.child("DtTm")) is not None:
        return timestamp(found)
    return day(node)


def fits(value: str) -> bool:
    """ISO 20022 amount text: digits, at most five decimal places, 18 digits in all."""
    match = AMOUNT.fullmatch(value)
    return match is not None and (
        len(match["whole"].lstrip("0") + (match["fraction"] or "")) <= MAX_DIGITS
    )


def decimal(node: Node) -> Decimal:
    value = node.text
    if not fits(value):
        raise ValueError(
            f"{MODULE}: {node.path}: {value!r} is not an amount of at most {MAX_DIGITS} digits"
        )
    return Decimal(value)


def countable(value: str) -> bool:
    """DecimalNumber text: at most 17 decimal places and 18 digits, outer zeros not counted."""
    match = DECIMAL.fullmatch(value)
    if match is None:
        return False
    fraction = (match["fraction"] or "").rstrip("0")
    whole = match["whole"].lstrip("0")
    return len(fraction) <= MAX_DECIMAL_PLACES and len(whole + fraction) <= MAX_DIGITS


def control_sum(node: Node) -> Decimal:
    """A ``CtrlSum``: the schema's DecimalNumber, wider than an amount."""
    value = node.text
    if not countable(value):
        raise ValueError(
            f"{MODULE}: {node.path}: {value!r} is not a decimal number of at most "
            f"{MAX_DIGITS} digits and {MAX_DECIMAL_PLACES} decimal places"
        )
    return Decimal(value)


def money(node: Node) -> Money:
    currency = node.attribute("Ccy")
    if not CURRENCY.fullmatch(currency):
        raise ValueError(f"{MODULE}: {node.path}: currency {currency!r} is not three letters")
    return Money(decimal(node), currency)


def count(node: Node) -> int:
    value = node.text
    if not COUNT.fullmatch(value):
        raise ValueError(f"{MODULE}: {node.path}: {value!r} is not a number of transactions")
    return int(value)


def optional[T](node: Node, name: str, reader: Callable[[Node], T]) -> T | None:
    found = node.child(name)
    return None if found is None else reader(found)


def party(node: Node) -> Party:
    address = node.child("PstlAdr")
    identity = node.child("Id")
    organisation = None if identity is None else identity.child("OrgId")
    person = None if identity is None else identity.child("PrvtId")
    holder = organisation if organisation is not None else person
    return Party(
        name=text(node, "Nm"),
        country=None if address is None else text(address, "Ctry"),
        town=None if address is None else text(address, "TwnNm"),
        lines=() if address is None else tuple(line.text for line in address.all("AdrLine")),
        lei=None if organisation is None else text(organisation, "LEI"),
        identifier=None if holder is None else _first_other(holder),
        private=organisation is None and person is not None and _first_other(person) is not None,
    )


def _first_other(holder: Node) -> str | None:
    others = holder.all("Othr")
    return None if not others else required(others[0], "Id")


def account(node: Node) -> Account:
    identity = node.need("Id")
    iban = text(identity, "IBAN")
    return Account(
        iban=iban,
        other=None if iban is not None else required(identity, "Othr", "Id"),
        currency=text(node, "Ccy"),
    )


def agent(node: Node) -> Agent:
    institution = node.need("FinInstnId")
    return Agent(
        bic=text(institution, "BICFI") or text(institution, "BIC"),
        member=text(institution, "ClrSysMmbId", "MmbId"),
        name=text(institution, "Nm"),
        other=text(institution, "Othr", "Id"),
    )


def remittance(node: Node) -> Remittance:
    return Remittance(
        unstructured=tuple(line.text for line in node.all("Ustrd")),
        references=tuple(
            required(structured, "CdtrRefInf", "Ref")
            for structured in node.all("Strd")
            if structured.child("CdtrRefInf") is not None
        ),
    )
