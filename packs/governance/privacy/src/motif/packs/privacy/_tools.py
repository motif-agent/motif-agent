from typing import Any

from motif.agent.core.values import json_object
from motif.packs.privacy import retention


async def evaluate_retention(
    starts: dict[str, str], on: str, *, purpose_ended: str | None = None
) -> dict[str, Any]:
    """Whether personal information must be kept ("retain"), must be destroyed ("destroy") or
    may be kept ("may_retain") on the ISO date `on`, under Korean law.

    `starts` maps record categories to the ISO date each retention period runs from:
    advertising, contract, payment, complaint (e-commerce records), internet_log,
    tax_book (the statutory filing deadline), commercial_book (the day the books closed),
    commercial_slip, service_account (the user's last use). `purpose_ended` is the ISO date
    the processing purpose was achieved, or null while it continues.

    Returns starts, on, purpose_ended, obligation, until (the last day the data must, could
    or may be kept, or null), applied (rule ids) and sources (the articles)."""
    return json_object(retention.evaluate(starts, on, purpose_ended=purpose_ended))
