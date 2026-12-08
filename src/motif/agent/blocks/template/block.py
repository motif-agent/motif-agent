from collections.abc import Mapping

from motif.agent.blocks.template.service import rendered
from motif.agent.sdk import Context, block


@block(role="template.render", description="Template response")
async def render(ctx: Context, template: str, values: Mapping[str, object]) -> str:
    return rendered(template, values)
