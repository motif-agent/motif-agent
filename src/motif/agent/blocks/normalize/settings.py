"""What a profile may set for ``normalize``."""

from collections.abc import Sequence

from motif.agent.blocks.normalize.service import NormalizeStep
from motif.agent.sdk.profile import Setting


def require_steps(value: Sequence[NormalizeStep]) -> None:
    if isinstance(value, str) or not all(callable(step) for step in value):
        raise ValueError("must be a sequence of functions from text to text")


steps: Setting[Sequence[NormalizeStep]] = Setting("normalize.steps", check=require_steps)

__all__ = ["steps"]
