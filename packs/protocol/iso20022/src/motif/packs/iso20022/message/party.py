"""Parties, accounts, agents and remittance information shared by the payment messages."""

from dataclasses import dataclass

MODULE = "packs/iso20022/message/party.py"


def _texts(field: str, value: object) -> None:
    if not isinstance(value, tuple) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{MODULE}: {field}: must be a tuple of non-empty strings")


def _optional(field: str, value: object) -> None:
    if value is not None and (not isinstance(value, str) or not value):
        raise ValueError(f"{MODULE}: {field}: must be None or non-empty text")


@dataclass(frozen=True)
class Party:
    """``lei`` and ``identifier`` come from ``Id``; ``private`` reads them from ``PrvtId``."""

    name: str | None = None
    country: str | None = None
    town: str | None = None
    lines: tuple[str, ...] = ()
    lei: str | None = None
    identifier: str | None = None
    private: bool = False

    def __post_init__(self) -> None:
        for field in ("name", "country", "town", "lei", "identifier"):
            _optional(field, getattr(self, field))
        _texts("lines", self.lines)
        if not isinstance(self.private, bool):
            raise ValueError(f"{MODULE}: private: must be a bool")
        if self.private and (self.identifier is None or self.lei is not None):
            raise ValueError(f"{MODULE}: private: a private person has an identifier and no LEI")


@dataclass(frozen=True)
class Account:
    """Exactly one of ``iban`` and ``other`` is set; the IBAN check digits are not checked here."""

    iban: str | None = None
    other: str | None = None
    currency: str | None = None

    def __post_init__(self) -> None:
        for field in ("iban", "other", "currency"):
            _optional(field, getattr(self, field))
        if (self.iban is None) == (self.other is None):
            raise ValueError(f"{MODULE}: account: needs exactly one of iban and other")


@dataclass(frozen=True)
class Agent:
    """A financial institution: ``bic``, a clearing ``member`` id, a ``name`` or an ``other`` id."""

    bic: str | None = None
    member: str | None = None
    name: str | None = None
    other: str | None = None

    def __post_init__(self) -> None:
        for field in ("bic", "member", "name", "other"):
            _optional(field, getattr(self, field))


@dataclass(frozen=True)
class Remittance:
    """``references`` are the structured creditor references (``Strd/CdtrRefInf/Ref``)."""

    unstructured: tuple[str, ...] = ()
    references: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _texts("unstructured", self.unstructured)
        _texts("references", self.references)


__all__ = ["Account", "Agent", "Party", "Remittance"]
