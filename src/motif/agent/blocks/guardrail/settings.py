from collections.abc import Sequence

from motif.agent.blocks.guardrail.service import GuardrailCheck
from motif.agent.sdk.profile import Setting


def require_checks(value: Sequence[GuardrailCheck]) -> None:
    if isinstance(value, str) or not all(callable(check) for check in value):
        raise ValueError("blocks/guardrail/settings.py: must be a sequence of guardrail checks")


baseline: Setting[Sequence[GuardrailCheck]] = Setting(
    "guardrail.baseline", check=require_checks, append=True
)

__all__ = ["baseline"]
