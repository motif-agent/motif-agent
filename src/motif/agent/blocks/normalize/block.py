from collections.abc import Sequence

from motif.agent.blocks.common import require_bounded_text
from motif.agent.blocks.normalize.service import DEFAULT_STEPS, NormalizeStep
from motif.agent.blocks.normalize.service import steps as steps_setting
from motif.agent.sdk import Context, block

MODULE = "blocks/normalize/block.py"


def step_name(step: NormalizeStep) -> str:
    return getattr(step, "__name__", type(step).__name__)


@block(
    role="normalize",
    description="Normalize Unicode, control characters and whitespace",
    settings=[steps_setting],
)
async def normalize(
    ctx: Context, text: str, *, steps: Sequence[NormalizeStep] = DEFAULT_STEPS
) -> str:
    require_bounded_text(MODULE, "text", text)
    for step in steps:
        text = step(text)
        if not isinstance(text, str):
            raise ValueError(f"{MODULE}: steps: step '{step_name(step)}' must return a string")
    return text
