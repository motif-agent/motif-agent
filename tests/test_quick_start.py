import contextlib
import io
from pathlib import Path

from motif.agent.sdk import Runtime, SecurityPosture

README = Path(__file__).resolve().parents[1] / "README.md"


def readme_quick_start() -> str:
    readme = README.read_text(encoding="utf-8")
    section = readme[readme.index("## 퀵스타트") :]
    start = section.index("```python\n") + len("```python\n")
    return section[start : section.index("```", start)]


def test_the_readme_quick_start_runs_and_releases() -> None:
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        exec(compile(readme_quick_start(), "README.md", "exec"), {"__name__": "quick_start"})
    assert printed.getvalue().strip() == "release"


def test_the_development_entry_reports_the_development_posture() -> None:
    runtime = Runtime.development(models={})
    assert runtime.security_report().posture is SecurityPosture.DEVELOPMENT
