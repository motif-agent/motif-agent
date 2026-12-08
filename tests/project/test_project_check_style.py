import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_style", ROOT / "scripts" / "check_style.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def rooted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "SOURCE", tmp_path / "src" / "motif")
    return tmp_path


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main() == 0
    assert capsys.readouterr().err == ""


def test_comments_are_refused_but_tool_directives_pass(rooted: Path) -> None:
    path = write(
        rooted,
        "a.py",
        "x = 1  # why\n# note\ny: int = 2  # type: ignore[misc]\nz = 3  # noqa: E501\n",
    )
    assert [problem.split(": ")[0] for problem in checker.comment_problems(path)] == [
        "a.py:1",
        "a.py:2",
    ]


def test_docstrings_are_one_line_except_tool_descriptions(rooted: Path) -> None:
    body = '"""One line."""\n\n\ndef f() -> None:\n    """Two\n\n    lines."""\n'
    assert len(list(checker.docstring_problems(write(rooted, "m.py", body)))) == 1
    assert list(checker.docstring_problems(write(rooted, "_tools.py", body))) == []


def test_error_messages_start_with_a_module_path(rooted: Path) -> None:
    path = write(
        rooted,
        "src/motif/packs/demo/rate.py",
        'MODULE = "packs/demo/rate.py"\n'
        "def a(x):\n"
        '    raise ValueError(f"{MODULE}: x: bad")\n'
        "def b(x):\n"
        '    raise ValueError("packs/demo/rate.py: x: bad")\n'
        "def c(x):\n"
        '    raise ValueError("blocks/other.py: x: bad")\n'
        "def d(x):\n"
        '    raise ValueError("x is bad")\n'
        "def e(x):\n"
        '    raise ValueError(f"{x} is bad")\n'
        "def f(x):\n"
        "    raise ValueError(x)\n",
    )
    known = frozenset({"packs/demo/rate.py", "blocks/other.py"})
    found = list(checker.message_problems(path, known))
    assert [problem.split(": ")[0] for problem in found] == [
        "src/motif/packs/demo/rate.py:9",
        "src/motif/packs/demo/rate.py:11",
    ]
    assert "packs/demo/rate.py" in checker.module_paths()


def test_packs_take_no_float(rooted: Path) -> None:
    path = write(rooted, "src/motif/packs/demo/rate.py", "def d(x):\n    return float(x)\n")
    assert "float() in a pack" in next(iter(checker.pack_problems(path)))


def test_the_clock_is_read_only_where_it_is_owned(rooted: Path) -> None:
    owned = write(rooted, "src/motif/agent/sdk/execution/runtime.py", "datetime.now(UTC)\n")
    stray = write(rooted, "src/motif/agent/blocks/x.py", "today = date.today()\n")
    assert list(checker.clock_problems(owned)) == []
    assert "injected clock" in next(iter(checker.clock_problems(stray)))


def test_test_files_are_named_after_their_folder(rooted: Path) -> None:
    good = write(rooted, "tests/app/test_app_http.py", "")
    bad = write(rooted, "tests/app/test_http.py", "")
    top = write(rooted, "tests/test_top.py", "")
    assert list(checker.test_name_problems(good)) == []
    assert list(checker.test_name_problems(top)) == []
    assert "are named test_app_<topic>.py" in next(iter(checker.test_name_problems(bad)))


def test_failures_are_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(checker, "problems", lambda: ["a.py:1: a comment"])
    assert checker.main() == 1
    assert "FAIL a.py:1: a comment" in capsys.readouterr().err
