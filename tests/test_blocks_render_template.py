import pytest

from block_fakes import running
from motif.agent.blocks.render_template import TemplateInvalid, placeholders, render_template
from motif.agent.blocks.render_template.service import render


def test_render_substitutes_every_placeholder_as_text() -> None:
    template = "Hello $name, you owe ${amount} won ($$ sign kept)."
    assert render(template, {"name": "Kim", "amount": 1200}) == (
        "Hello Kim, you owe 1200 won ($ sign kept)."
    )


def test_render_keeps_falsy_values_that_are_not_none() -> None:
    assert render("[$a|$b|$c]", {"a": 0, "b": "", "c": False}) == "[0||False]"


def test_render_ignores_extra_values() -> None:
    assert render("only $x", {"x": "1", "unused": "2"}) == "only 1"


def test_render_does_not_expand_placeholders_inside_values() -> None:
    values = {"name": "$secret ${secret}", "secret": "leaked"}
    assert render("Hi $name", values) == "Hi $secret ${secret}"


@pytest.mark.parametrize(
    ("values", "missing"),
    [({}, "name, amount"), ({"name": "Kim"}, "amount"), ({"name": None, "amount": 1}, "name")],
)
def test_render_reports_every_missing_value(values: dict[str, object], missing: str) -> None:
    with pytest.raises(TemplateInvalid, match=f"missing a value for: {missing}$"):
        render("$name owes $amount", values)


@pytest.mark.parametrize("template", ["cost: $5", "broken ${name", "${이름}", "trailing $"])
def test_malformed_templates_are_refused(template: str) -> None:
    with pytest.raises(TemplateInvalid, match="malformed placeholder"):
        render(template, {"name": "x"})
    with pytest.raises(TemplateInvalid):
        placeholders(template)


def test_placeholders_lists_each_name_once_in_order() -> None:
    assert placeholders("$b $a ${b} $$c") == ("b", "a")
    assert placeholders("no placeholders") == ()


async def test_render_template_block_runs_in_the_runtime() -> None:
    async with running() as ctx:
        assert await render_template(
            ctx, "${greeting}, $who!", {"greeting": "Hi", "who": "you"}
        ) == ("Hi, you!")
        with pytest.raises(TemplateInvalid, match="who"):
            await render_template(ctx, "${greeting}, $who!", {"greeting": "Hi"})
