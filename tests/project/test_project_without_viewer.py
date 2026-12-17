import json
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]

WITHOUT_VIEWER = """
import sys
from importlib.abc import MetaPathFinder


class NoViewer(MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "motif.viewer" or name.startswith("motif.viewer."):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


sys.meta_path.insert(0, NoViewer())
"""

SECURE_RUN = """
import contextlib, io, json, tempfile
from pathlib import Path
from app_support import TEST_PRINCIPAL, secure_kwargs
from motif.agent import App
from motif.agent.cli.commands import main
from motif.agent.sdk import Context, ReleaseResult

with tempfile.TemporaryDirectory() as directory:
    app = App.secure(**secure_kwargs(Path(directory)), summary=False)

    @app.agent
    async def plain(ctx: Context) -> ReleaseResult:
        return await ctx.release(7)

    value = app.run(plain, principal=TEST_PRINCIPAL).value
loaded = sorted(name for name in sys.modules if name.startswith("motif.viewer"))
try:
    import motif.agent.devtools.manifest
    manifest = "imported"
except ModuleNotFoundError as missing:
    manifest = str(missing)
errors = io.StringIO()
with contextlib.redirect_stderr(errors):
    code = main(["manifest", "--app", "nowhere:app"])
print(json.dumps({"value": value, "loaded": loaded, "manifest": manifest,
                  "code": code, "cli": errors.getvalue()}))
"""


def test_a_secure_app_runs_without_motif_viewer() -> None:
    result = subprocess.run(
        [sys.executable, "-c", WITHOUT_VIEWER + SECURE_RUN],
        capture_output=True,
        text=True,
        check=True,
        env=None,
        cwd=TESTS,
    )
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report["value"] == 7
    assert report["loaded"] == []
    assert "pip install 'motif-agent[viewer]'" in report["manifest"]
    assert report["code"] == 2
    assert "needs motif-viewer, which is not installed" in report["cli"]


APP_COMMANDS = """
import contextlib, io, json
from motif.agent.cli.commands import main

found = []
for argv in (
    ["check", "--app", "devtools_support:build"],
    ["check", "--app", "devtools_support:build", "--static"],
    ["run", "--app", "devtools_support:build", "--agent", "a"],
):
    errors = io.StringIO()
    with contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
        code = main(argv)
    found.append([code, errors.getvalue()])
print(json.dumps(found))
"""


def test_commands_that_load_an_app_name_the_missing_viewer_extra() -> None:
    result = subprocess.run(
        [sys.executable, "-c", WITHOUT_VIEWER + APP_COMMANDS],
        capture_output=True,
        text=True,
        check=True,
        env=None,
        cwd=TESTS,
    )
    for code, errors in json.loads(result.stdout.strip().splitlines()[-1]):
        assert code == 2
        assert "pip install 'motif-agent[viewer]'" in errors
