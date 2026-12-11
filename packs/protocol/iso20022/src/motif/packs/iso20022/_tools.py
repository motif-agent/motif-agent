import asyncio
from collections.abc import Callable
from types import MappingProxyType
from typing import Any

from motif.agent.core.values import json_object, json_value
from motif.packs.iso20022 import amount, totals
from motif.packs.iso20022 import currency as currencies
from motif.packs.iso20022.identifier import bic, iban, lei
from motif.packs.iso20022.message import initiation, kind, statement, status, transfer

PARSERS: MappingProxyType[kind.Kind, Callable[[str], object]] = MappingProxyType(
    {
        kind.Kind.INITIATION: initiation.parse,
        kind.Kind.TRANSFER: transfer.parse,
        kind.Kind.STATEMENT: statement.parse,
        kind.Kind.STATUS: status.parse,
    }
)


def _parsed(xml: str) -> dict[str, Any]:
    found = kind.parse(xml)
    return {"kind": found.kind.value, "message": json_value(PARSERS[found.kind](xml))}


async def parse_message(xml: str) -> dict[str, Any]:
    """Read an ISO 20022 pain.001, pacs.008, camt.053 or pain.002 message given as XML text.
    Gives {"kind": "pain.001", "message": {...}}; amounts are {"amount": "12.50",
    "currency": "EUR"} with the amount as text, dates are ISO 8601."""
    return await asyncio.to_thread(_parsed, xml)


async def reconcile_totals(xml: str) -> list[dict[str, Any]]:
    """Compare the declared transaction count (NbOfTxs) and control sum (CtrlSum) of a
    pain.001 or pacs.008 message, given as XML text, with its transactions. Gives one
    {"code", "target", "declared", "actual"} per mismatch, numbers as text; empty if they agree."""
    found = await asyncio.to_thread(totals.reconcile, xml)
    return [json_object(item) for item in found]


async def validate_iban(value: str) -> dict[str, Any]:
    """Check an IBAN's country, length and check digits; spaces and case are ignored.
    Gives {"valid", "value", "reason"} with the IBAN without spaces."""
    return json_object(iban.validate(value))


async def validate_bic(value: str) -> dict[str, Any]:
    """Check the format of a BIC (SWIFT code) of 8 or 11 characters.
    Gives {"valid", "value", "reason"}."""
    return json_object(bic.validate(value))


async def validate_lei(value: str) -> dict[str, Any]:
    """Check a 20-character LEI's format and check digits. Gives {"valid", "value", "reason"}."""
    return json_object(lei.validate(value))


async def validate_currency(code: str) -> dict[str, Any]:
    """Check that a three-letter ISO 4217 code is a currency with known decimal places.
    Gives {"valid", "value", "reason"}."""
    return json_object(currencies.validate(code))


async def validate_amount(value: str, currency: str) -> dict[str, Any]:
    """Check that an amount, given as decimal text such as "12.5", is not negative and has no
    more decimal places than its currency allows (2 for EUR, 0 for JPY, 3 for KWD).
    Gives {"valid", "value", "reason"} with a valid amount written to those places."""
    return json_object(amount.validate(value, currency))
