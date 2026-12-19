"""Which ISO 20022 message a document is, from its namespace; unsupported versions are refused."""

import re
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from xml.etree.ElementTree import Element

from tystio.packs.iso20022 import _xml

MODULE = "packs/iso20022/message/kind.py"
PREFIX = "urn:iso:std:iso:20022:tech:xsd:"
IDENTIFIER = re.compile(r"[a-z]{4}\.[0-9]{3}\.[0-9]{3}\.[0-9]{2}")


class Kind(StrEnum):
    INITIATION = "pain.001"
    TRANSFER = "pacs.008"
    STATEMENT = "camt.053"
    STATUS = "pain.002"


VERSIONS: MappingProxyType[Kind, tuple[str, ...]] = MappingProxyType(
    {
        Kind.INITIATION: tuple(f"pain.001.001.{v}" for v in ("03", "08", "09", "10", "11")),
        Kind.TRANSFER: tuple(f"pacs.008.001.{v}" for v in ("02", "08", "09", "10")),
        Kind.STATEMENT: tuple(f"camt.053.001.{v}" for v in ("02", "04", "06", "08", "10")),
        Kind.STATUS: tuple(f"pain.002.001.{v}" for v in ("03", "10", "11")),
    }
)
ROOTS = MappingProxyType(
    {
        Kind.INITIATION: "CstmrCdtTrfInitn",
        Kind.TRANSFER: "FIToFICstmrCdtTrf",
        Kind.STATEMENT: "BkToCstmrStmt",
        Kind.STATUS: "CstmrPmtStsRpt",
    }
)


@dataclass(frozen=True)
class MessageType:
    """``version`` is the full identifier, such as ``pain.001.001.09``."""

    kind: Kind
    version: str

    @property
    def namespace(self) -> str:
        return PREFIX + self.version


def _supported() -> str:
    return ", ".join(version for versions in VERSIONS.values() for version in versions)


def typed(root: Element) -> MessageType:
    if _xml.local(root.tag) != "Document":
        raise ValueError(f"{MODULE}: data: the root element must be Document")
    space = _xml.namespace(root.tag)
    identifier = space.removeprefix(PREFIX)
    match = IDENTIFIER.fullmatch(identifier) if space.startswith(PREFIX) else None
    if match is None:
        raise ValueError(f"{MODULE}: data: {space!r} is not an ISO 20022 message namespace")
    found = next((kind for kind in Kind if identifier in VERSIONS[kind]), None)
    if found is None:
        raise ValueError(
            f"{MODULE}: data: {identifier} is not a supported message; supported: {_supported()}"
        )
    return MessageType(found, identifier)


def parse(data: bytes | str) -> MessageType:
    """The whole document is read with the same limits as the message parsers."""
    return typed(_xml.read(data))


__all__ = ["ROOTS", "VERSIONS", "Kind", "MessageType", "parse"]
