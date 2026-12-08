from motif.agent.blocks.resolve_date.service import DateRules
from motif.agent.sdk.profile import Setting


def require_rules(value: DateRules) -> None:
    if not callable(value):
        raise ValueError(
            "blocks/resolve_date/settings.py: must be a function of the expression and today"
        )


rules: Setting[DateRules] = Setting("date.rules", check=require_rules)

__all__ = ["rules"]
