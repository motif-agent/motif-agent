from typing import Any

from motif.agent.core.values import json_object
from motif.packs.antimoneylaundering import currency, diligence, suspicious


async def evaluate_currency(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    """Whether cash transactions call for a currency transaction report under Korean law.

    Each transaction is {"customer": text, "day": ISO business day, "direction": "paid" or
    "received", "amount": {"amount": decimal text, "currency": "KRW"}}. Cash a customer paid
    or received in one business day is summed, payments and receipts apart.

    Returns transactions, totals (customer, day, direction, amount, count, report, applied),
    report (true when any total is reportable), applied (rule ids) and sources (articles)."""
    return json_object(currency.evaluate(transactions))


async def evaluate_suspicious(grounds: dict[str, str], on: str) -> dict[str, Any]:
    """Records the grounds for a suspicious transaction report on the ISO date `on`. There is
    no amount threshold: the caller judges each ground.

    `grounds` maps ground ids to the reason found: illegal_property (the property is
    suspected to be illegal), laundering_suspected (the customer is suspected of money
    laundering or terrorist financing), investigator_report (staff reported it to an
    investigative agency). An empty object means nothing to report.

    Returns on, grounds, report, deadline ("without_delay" or null), applied and sources."""
    return json_object(suspicious.evaluate(grounds, on))


async def evaluate_diligence(
    kind: str, on: str, *, amount: dict[str, str] | None = None
) -> dict[str, Any]:
    """Whether a transaction calls for customer due diligence on the ISO date `on`.

    `kind` is account_opening (any amount), wire_transfer (amount in KRW),
    foreign_exchange (amount in USD) or other (an occasional transaction, amount in KRW).
    `amount` is {"amount": decimal text, "currency": code}, converted by the caller.

    Returns kind, on, amount, required, threshold, applied and sources."""
    return json_object(diligence.evaluate(kind, on, amount=amount))
