"""What a profile may set for ``guardrail``."""

from collections.abc import Sequence

from motif.agent.blocks.guardrail.service import GuardrailCheck
from motif.agent.sdk.profile import Setting


def require_checks(value: Sequence[GuardrailCheck]) -> None:
    if isinstance(value, str) or not all(callable(check) for check in value):
        raise ValueError("must be a sequence of guardrail checks")


baseline: Setting[Sequence[GuardrailCheck]] = Setting("guardrail.baseline", check=require_checks)

__all__ = ["baseline"]
