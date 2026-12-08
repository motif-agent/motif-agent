from collections.abc import Sequence

from motif.agent.blocks.normalize.service import DEFAULT_STEPS, NormalizeStep
from motif.agent.blocks.normalize.settings import steps as steps_setting
from motif.agent.sdk import Context, block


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
    if not isinstance(text, str):
        raise ValueError("blocks/normalize/block.py: text: must be a string")
    for step in steps:
        text = step(text)
        if not isinstance(text, str):
            raise ValueError(
                f"blocks/normalize/block.py: steps: step '{step_name(step)}' must return a string"
            )
    return text
