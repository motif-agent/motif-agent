import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_shape", ROOT / "scripts" / "check_shape.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


@pytest.fixture
def rooted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "CORE", tmp_path / "src" / "motif" / "agent")
    monkeypatch.setattr(checker, "BASELINE", tmp_path / "scripts" / "shape_baseline.txt")
    (tmp_path / "src" / "motif" / "agent").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    return tmp_path


def problems_of(root: Path, source: str) -> list[str]:
    path = root / "packs" / "language" / "demo" / "demo.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return [problem.split(": ", 1)[1] for problem in checker.problems_in(path)]


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main() == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("source", "code"),
    [
        ("def f(text, strict=False):\n    return text\n", "MOT101"),
        ("def f() -> tuple[int, int, int]:\n    return 1, 2, 0\n", "MOT102"),
        ("def f() -> tuple[str, int, bool, bool] | None:\n    return None\n", "MOT102"),
        ("def f(months):\n    return months * 12\n", "MOT103"),
        ("def f(rate):\n    return rate / 0.25\n", "MOT103"),
        (
            "def f(last):\n"
            "    if last == 'ones':\n        return 1\n"
            "    if last in ('tens', 'scale'):\n        return 2\n"
            "    return 0\n",
            "MOT104",
        ),
        (
            "def f(words):\n"
            "    for word in words:\n"
            "        a = b = c = d = e = f = g = h = i = j = k = word\n"
            "    return a\n",
            "MOT105",
        ),
        (
            "def f(x):\n"
            "    if x == 0:\n        return 0\n"
            "    elif x == 1:\n        return 1\n"
            "    elif x == 2:\n        return 2\n"
            "    elif x == 10:\n        return 10\n"
            "    elif x == 100:\n        return 100\n"
            "    return None\n",
            "MOT106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if part['k{n}']:\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "MOT106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if part.get('k{n}'):\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "MOT106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if 'k{n}' in part:\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "MOT106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if 'k{n}' not in part:\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "MOT106",
        ),
        (
            "def f(part):\n"
            + "".join(
                f"    if part.get('k') == {n}:\n        return {n % 2}\n"
                for n in (0, 1, 2, 10, 100)
            )
            + "    return None\n",
            "MOT106",
        ),
        ("TWELVE = 12\n", "MOT108"),
        ("def f(a, b, c, d, e, g, h):  # noqa: PLR0913\n    return a\n", "MOT107"),
    ],
)
def test_each_shape_rule_reports_its_code(rooted: Path, source: str, code: str) -> None:
    reported = problems_of(rooted, source)
    assert [problem.split(" ", 1)[0] for problem in reported] == [code]


@pytest.mark.parametrize(
    "source",
    [
        "def f(text, *, strict=False):\n    return text\n",
        "def f() -> tuple[int, int]:\n    return 1, 2\n",
        "def f() -> tuple[int, ...]:\n    return (1, 2, 0)\n",
        "MONTHS_PER_YEAR = 12\n\n\ndef f(months):\n    return months * MONTHS_PER_YEAR\n",
        "def f(value):\n    return value * 100 + 10 - 2 * -1 + 0\n",
        "HUNDRED = 'hundred'\n",
        "def f(x):\n    if x == 0:\n        return 0\n    return 1 if x == 'a' else 2\n",
        "def f(text, strict=False):  # noqa: MOT101 -- mirrors the service query\n"
        "    return text\n",
        "def f(a, b, c, d, e, g, h):  # noqa: PLR0913 -- mirrors the service query\n    return a\n",
    ],
)
def test_shapes_inside_the_rules_or_excused_with_a_reason_pass(rooted: Path, source: str) -> None:
    assert problems_of(rooted, source) == []


def test_a_noqa_only_excuses_the_codes_it_names(rooted: Path) -> None:
    source = "def f(text, strict=False):  # noqa: MOT102 -- wrong code\n    return text\n"
    assert [problem.split(" ", 1)[0] for problem in problems_of(rooted, source)] == ["MOT101"]


def test_a_failure_is_printed_and_fails_the_run(
    rooted: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = rooted / "packs" / "language" / "demo"
    source = project / "src" / "motif" / "packs" / "demo"
    source.mkdir(parents=True)
    (project / "pyproject.toml").write_text("", encoding="utf-8")
    (source / "rates.py").write_text("def f(rate):\n    return rate * 12\n", encoding="utf-8")
    assert checker.main() == 1
    assert "MOT103 f: the number 12" in capsys.readouterr().err


def test_the_core_keeps_the_shape_rules_but_not_the_number_rule(rooted: Path) -> None:
    core = rooted / "src" / "motif" / "agent" / "x.py"
    core.write_text(
        "def f(kind):\n    return kind == 'a' or kind == 'b' or kind == 'c' or 12\n",
        encoding="utf-8",
    )
    found = checker.core_problems({})
    assert len(found) == 1 and "MOT104" in found[0]


def test_the_core_baseline_allows_older_findings_and_must_shrink_with_them(rooted: Path) -> None:
    core = rooted / "src" / "motif" / "agent" / "x.py"
    core.write_text("def f(a=1):\n    return a\n\n\ndef g(b=2):\n    return b\n", "utf-8")
    assert len(checker.core_problems({})) == 2
    checker.write_baseline()
    assert checker.read_baseline() == {("src/motif/agent/x.py", "MOT101"): 2}
    assert checker.core_problems(checker.read_baseline()) == []
    core.write_text(
        "def f(a=1):\n    return a\n\n\ndef g(b=2):\n    return b\n\n\ndef h(c=3):\n    return c\n",
        "utf-8",
    )
    assert any("the baseline allows 2" in p for p in checker.core_problems(checker.read_baseline()))
    core.write_text("def f(*, a=1):\n    return a\n", "utf-8")
    assert any("run --write-baseline" in p for p in checker.core_problems(checker.read_baseline()))
