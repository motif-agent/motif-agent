from typing import Any

from motif.agent.core.values import json_object
from motif.packs.privacy import retention


async def evaluate_retention(
    starts: dict[str, str], on: str, *, purpose_ended: str | None = None
) -> dict[str, Any]:
    """Whether personal information must be kept ("retain"), must be destroyed ("destroy"),
    must be destroyed or stored apart ("destroy_or_separate") or may be kept ("may_retain") on
    the ISO date `on`, under Korean law. A decision aid, not legal advice: verify the result
    against the law in force before acting on it.

    `starts` maps record categories to the ISO date each retention period runs from:
    advertising, contract, payment, complaint (e-commerce records), telecom_record,
    local_call_record and internet_log (records a telecommunications business operator must
    keep for at least 12, 6 and 3 months; the periods are minimums and bind only such
    operators), tax_book and offshore_tax_book (tax books kept 5 years, or 7 for offshore
    transactions, from the statutory filing deadline), commercial_book (the day the books
    closed), commercial_slip, service_account (the user's last use; the former one-year
    inactive account rule, in force 2020-08-05 to 2023-09-14, let the data be destroyed or
    stored apart). `purpose_ended` is the ISO date the processing purpose was achieved, or null
    while it continues.

    Returns starts, on, purpose_ended, obligation, until (the last day the data must, could
    or may be kept, or null), applied (rule ids) and sources (the articles)."""
    return json_object(retention.evaluate(starts, on, purpose_ended=purpose_ended))
