import contextlib
import io
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ("docs/recipes.md", "docs/recipes.ko.md")
FENCE = re.compile(r"```(\w+)\n(.*?)```(?:\s*```text\n(.*?)```)?", re.DOTALL)


def examples(name: str) -> list[tuple[str, str | None]]:
    guide = (ROOT / name).read_text(encoding="utf-8")
    return [
        (code, printed) for language, code, printed in FENCE.findall(guide) if language == "python"
    ]


def test_every_recipe_guide_example_runs_and_prints_what_the_guide_shows() -> None:
    namespace: dict[str, object] = {"__name__": "recipe_guide"}
    found = examples(GUIDES[0])
    assert len(found) == 10
    for number, (code, expected) in enumerate(found):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            # A real file name would make inspect read the guide itself as Python source.
            exec(compile(code, f"<recipe guide example {number}>", "exec"), namespace)
        assert printed.getvalue() == (expected or "")


def test_the_guides_share_their_examples_and_outputs() -> None:
    english, korean = (examples(name) for name in GUIDES)
    assert english == korean
