import re
from datetime import date, datetime
from decimal import Decimal
from xml.etree.ElementTree import Element, SubElement, tostring

from tystio.agent.contracts import Money, Validation
from tystio.packs.iso20022 import amount, currency
from tystio.packs.iso20022.identifier import bic, iban, lei
from tystio.packs.iso20022.message import _xml_read
from tystio.packs.iso20022.message.kind import PREFIX
from tystio.packs.iso20022.message.party import Account, Agent, Party, Remittance

MODULE = "packs/iso20022/message/_xml_write.py"
MAX_IDENTIFIER = 35
MAX_NAME = 140
MAX_LEGACY_NAME = 70
MAX_LINE = 70
MAX_LINES = 7
MAX_REMITTANCE = 140
COUNTRY = re.compile(r"[A-Z]{2}")
CODE = re.compile(r"[A-Z]{3,4}")
FORBIDDEN = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
LEGACY_BIC = re.compile(r"[A-Z]{6}[A-Z2-9][A-NP-Z0-9](?:[A-Z0-9]{3})?")


def child(parent: Element, name: str) -> Element:
    return SubElement(parent, name)


def add(parent: Element, name: str, value: str | None) -> None:
    """A child with ``value`` as its text; ``None`` writes nothing."""
    if value is not None:
        SubElement(parent, name).text = _characters(name, value)


def _characters(name: str, value: str) -> str:
    # Why: ElementTree writes any character, so a control character or a lone surrogate
    # would give XML that no XML 1.0 parser, ours included, reads back.
    if (found := FORBIDDEN.search(value)) is not None:
        raise ValueError(
            f"{MODULE}: {name}: U+{ord(found.group()):04X} is a character XML 1.0 does not allow"
        )
    return value


def text(name: str, value: object, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{MODULE}: {name}: must be text of 1 to {limit} characters")
    return value


def identifier(name: str, value: object) -> str | None:
    return text(name, value, MAX_IDENTIFIER)


def code(name: str, value: object) -> str | None:
    if value is not None and (not isinstance(value, str) or not CODE.fullmatch(value)):
        raise ValueError(
            f"{MODULE}: {name}: must be a code of three or four capitals, such as TRF or SLEV"
        )
    return value


def _checked(name: str, validation: Validation) -> str:
    if not validation.valid:
        raise ValueError(f"{MODULE}: {name}: {validation.value!r}: {validation.reason}")
    return validation.value


def decimal(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise ValueError(f"{MODULE}: CtrlSum: must be a finite Decimal that is not negative")
    shown = format(value, "f")
    if not _xml_read.countable(shown):
        raise ValueError(
            f"{MODULE}: CtrlSum: {shown} has more than {_xml_read.MAX_DIGITS} digits or "
            f"{_xml_read.MAX_DECIMAL_PLACES} decimal places"
        )
    return shown


def money(parent: Element, name: str, value: Money) -> None:
    shown = _checked(name, amount.validate(value.amount, value.currency))
    SubElement(parent, name, Ccy=value.currency).text = shown


def timestamp(value: object) -> str:
    if not isinstance(value, datetime):
        raise ValueError(f"{MODULE}: CreDtTm: must be a datetime")
    return value.isoformat()


def moment(parent: Element, name: str, value: object, *, legacy: bool) -> None:
    if not isinstance(value, date):
        raise ValueError(f"{MODULE}: {name}: must be a date or a datetime")
    if legacy and isinstance(value, datetime):
        raise ValueError(f"{MODULE}: {name}: version 03 takes a date, not a datetime")
    if legacy:
        add(parent, name, value.isoformat())
    elif isinstance(value, datetime):
        add(child(parent, name), "DtTm", value.isoformat())
    else:
        add(child(parent, name), "Dt", value.isoformat())


def _address(parent: Element, party: Party) -> None:
    if party.country is None and party.town is None and not party.lines:
        return
    if party.country is not None and not COUNTRY.fullmatch(party.country):
        raise ValueError(f"{MODULE}: Ctry: {party.country!r} is not a two-letter country code")
    if len(party.lines) > MAX_LINES:
        raise ValueError(f"{MODULE}: AdrLine: at most {MAX_LINES} address lines")
    address = child(parent, "PstlAdr")
    add(address, "TwnNm", text("TwnNm", party.town, MAX_NAME))
    add(address, "Ctry", party.country)
    for line in party.lines:
        add(address, "AdrLine", text("AdrLine", line, MAX_LINE))


def party(parent: Element, name: str, value: object, *, legacy: bool) -> None:
    if not isinstance(value, Party):
        raise ValueError(f"{MODULE}: {name}: must be a Party")
    if legacy and value.lei is not None:
        raise ValueError(f"{MODULE}: {name}: version 03 has no LEI element")
    node = child(parent, name)
    add(node, "Nm", text("Nm", value.name, MAX_LEGACY_NAME if legacy else MAX_NAME))
    _address(node, value)
    if value.lei is None and value.identifier is None:
        return
    if value.private:
        add(
            child(child(child(node, "Id"), "PrvtId"), "Othr"),
            "Id",
            identifier("Othr", value.identifier),
        )
        return
    organisation = child(child(node, "Id"), "OrgId")
    if value.lei is not None:
        add(organisation, "LEI", _checked("LEI", lei.validate(value.lei)))
    if value.identifier is not None:
        add(child(organisation, "Othr"), "Id", identifier("Othr", value.identifier))


def account(parent: Element, name: str, value: object) -> None:
    if value is None:
        return
    if not isinstance(value, Account):
        raise ValueError(f"{MODULE}: {name}: must be an Account")
    node = child(parent, name)
    held = child(node, "Id")
    if value.iban is not None:
        add(held, "IBAN", _checked("IBAN", iban.validate(value.iban)))
    else:
        add(child(held, "Othr"), "Id", identifier("Othr", value.other))
    if value.currency is not None:
        add(node, "Ccy", _checked("Ccy", currency.validate(value.currency)))


def agent(parent: Element, name: str, value: object, *, legacy: bool) -> None:
    if value is None:
        return
    if not isinstance(value, Agent):
        raise ValueError(f"{MODULE}: {name}: must be an Agent")
    institution = child(child(parent, name), "FinInstnId")
    if value.bic is not None:
        add(institution, "BIC" if legacy else "BICFI", _bic(value.bic, legacy=legacy))
    if value.member is not None:
        add(child(institution, "ClrSysMmbId"), "MmbId", identifier("MmbId", value.member))
    add(institution, "Nm", text("Nm", value.name, MAX_LEGACY_NAME if legacy else MAX_NAME))
    if value.other is not None:
        add(child(institution, "Othr"), "Id", identifier("Othr", value.other))


def _bic(value: str, *, legacy: bool) -> str:
    checked = _checked("BIC", bic.validate(value))
    if legacy and not LEGACY_BIC.fullmatch(checked):
        raise ValueError(
            f"{MODULE}: BIC: {checked!r}: version 03 needs six letters, then a letter or a digit "
            "2 to 9, then a letter other than O or a digit"
        )
    return checked


def remittance(parent: Element, value: object) -> None:
    if value is None:
        return
    if not isinstance(value, Remittance):
        raise ValueError(f"{MODULE}: RmtInf: must be a Remittance")
    node = child(parent, "RmtInf")
    for line in value.unstructured:
        add(node, "Ustrd", text("Ustrd", line, MAX_REMITTANCE))
    for reference in value.references:
        add(child(child(node, "Strd"), "CdtrRefInf"), "Ref", identifier("Ref", reference))


def document(version: str, name: str) -> tuple[Element, Element]:
    root = Element("Document", xmlns=PREFIX + version)
    return root, child(root, name)


def serialized(root: Element) -> bytes:
    return bytes(tostring(root, encoding="utf-8", xml_declaration=True))
