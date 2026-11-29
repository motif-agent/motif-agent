from collections.abc import Mapping

from motif.agent.blocks.render_template.service import render
from motif.agent.sdk import Context, block


@block(role="render_template", description="Template response")
async def render_template(ctx: Context, template: str, values: Mapping[str, object]) -> str:
    return render(template, values)
