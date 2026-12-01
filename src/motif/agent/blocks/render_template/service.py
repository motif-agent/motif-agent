from collections.abc import Mapping
from string import Template

from motif.agent.blocks.common import BlockInvalid


class TemplateInvalid(BlockInvalid): ...


def parsed(template: str) -> Template:
    parsed_template = Template(template)
    if not parsed_template.is_valid():
        raise TemplateInvalid(
            "blocks/render_template/service.py: template: has a malformed placeholder; "
            "write ${name} with an ASCII identifier and $$ for a dollar sign"
        )
    return parsed_template


def placeholders(template: str) -> tuple[str, ...]:
    return tuple(parsed(template).get_identifiers())


def render(template: str, values: Mapping[str, object]) -> str:
    parsed_template = parsed(template)
    names = parsed_template.get_identifiers()
    missing = [name for name in names if values.get(name) is None]
    if missing:
        raise TemplateInvalid(
            f"blocks/render_template/service.py: values: missing a value for: {', '.join(missing)}"
        )
    return parsed_template.substitute({name: str(values[name]) for name in names})
