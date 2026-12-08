import pytest

from block_fakes import running
from motif.agent.blocks import template
from motif.agent.blocks.template import TemplateInvalid
from motif.agent.blocks.template.service import placeholders, rendered


def test_render_substitutes_every_placeholder_as_text() -> None:
    template = "Hello $name, you owe ${amount} won ($$ sign kept)."
    assert rendered(template, {"name": "Kim", "amount": 1200}) == (
        "Hello Kim, you owe 1200 won ($ sign kept)."
    )


def test_render_keeps_falsy_values_that_are_not_none() -> None:
    assert rendered("[$a|$b|$c]", {"a": 0, "b": "", "c": False}) == "[0||False]"


def test_render_ignores_extra_values() -> None:
    assert rendered("only $x", {"x": "1", "unused": "2"}) == "only 1"


def test_render_does_not_expand_placeholders_inside_values() -> None:
    values = {"name": "$secret ${secret}", "secret": "leaked"}
    assert rendered("Hi $name", values) == "Hi $secret ${secret}"


@pytest.mark.parametrize(
    ("values", "missing"),
    [({}, "name, amount"), ({"name": "Kim"}, "amount"), ({"name": None, "amount": 1}, "name")],
)
def test_render_reports_every_missing_value(values: dict[str, object], missing: str) -> None:
    with pytest.raises(TemplateInvalid, match=f"missing a value for: {missing}$"):
        rendered("$name owes $amount", values)


@pytest.mark.parametrize("template", ["cost: $5", "broken ${name", "${이름}", "trailing $"])
def test_malformed_templates_are_refused(template: str) -> None:
    with pytest.raises(TemplateInvalid, match="malformed placeholder"):
        rendered(template, {"name": "x"})
    with pytest.raises(TemplateInvalid):
        placeholders(template)


def test_placeholders_lists_each_name_once_in_order() -> None:
    assert placeholders("$b $a ${b} $$c") == ("b", "a")
    assert placeholders("no placeholders") == ()


async def test_template_render_block_runs_in_the_runtime() -> None:
    async with running() as ctx:
        assert await template.render(
            ctx, "${greeting}, $who!", {"greeting": "Hi", "who": "you"}
        ) == ("Hi, you!")
        with pytest.raises(TemplateInvalid, match="who"):
            await template.render(ctx, "${greeting}, $who!", {"greeting": "Hi"})
