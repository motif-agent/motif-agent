from collections.abc import Mapping

from tystio.agent.blocks.template.service import rendered
from tystio.agent.sdk import Context, block


@block(role="template.render", description="Template response")
async def render(ctx: Context, template: str, values: Mapping[str, object]) -> str:
    return rendered(template, values)
