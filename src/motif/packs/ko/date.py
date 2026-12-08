"""Korean date rules for the standard ``date.resolve`` block: 내일, 다음 주 금요일, 3개월 후.

``date.resolve(ctx, "다음 주 금요일", today=today, rules=ko.date.resolve)``. The block uses
these rules when ``rules`` is left out, as it did before packs; passing them says so.
"""

from datetime import date

from motif.agent.blocks.date import resolve_by_rules


def resolve(expression: str, today: date) -> date | None:
    """The one date a Korean expression names, counted from ``today``, or None."""
    return resolve_by_rules(expression, today)


__all__ = ["resolve"]
