from typing import Any

from motif.agent.core.values import json_object
from motif.packs.antimoneylaundering import currency, diligence, suspicious


async def evaluate_currency(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    """Whether cash transactions call for a currency transaction report under Korean law.
    A decision aid, not legal advice: verify the result against the law in force.

    Each transaction is {"customer": text, "day": ISO business day, "direction": "paid" or
    "received", "amount": {"amount": decimal text, "currency": code}}. "customer" should be
    an identifier derived from the customer's real-name number, so that one person under one
    real name is one customer; it is read with Unicode NFKC, outer white space dropped and
    inner runs made one space, and control or invisible characters are refused. Korean won
    cash a customer paid or received in one business day is summed, payments and receipts
    apart. Foreign currency cash is not counted by the law: give it in its own currency,
    not converted to KRW, and it is listed under excluded.

    Returns transactions, totals (customer, day, direction, amount, count, report, due,
    applied), excluded (transaction and reason, the exclusion rule id), report (true when any
    total is reportable), applied (rule ids) and sources (articles). due is the ISO date by
    which a reportable total must be reported: the transaction day plus 30 days, the day
    itself not counted; a due day on a Saturday or public holiday is not moved to the next
    day here, so the date given is never later than the law's."""
    return json_object(currency.evaluate(transactions))


async def evaluate_suspicious(grounds: dict[str, str], on: str) -> dict[str, Any]:
    """Records the grounds for a suspicious transaction report on the ISO date `on`. There is
    no amount threshold: the caller judges each ground. A decision aid, not legal advice:
    verify the result against the law in force.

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
    A decision aid, not legal advice: verify the result against the law in force.

    `kind` is account_opening (any amount), wire_transfer (amount in KRW),
    foreign_exchange (amount in USD) or other (an occasional transaction, amount in KRW).
    `amount` is {"amount": decimal text, "currency": code}, converted by the caller.

    Returns kind, on, amount, required, threshold, applied and sources."""
    return json_object(diligence.evaluate(kind, on, amount=amount))
