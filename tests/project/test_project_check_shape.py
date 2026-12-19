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
    monkeypatch.setattr(checker, "CORE", tmp_path / "src" / "tystio" / "agent")
    (tmp_path / "src" / "tystio" / "agent").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    return tmp_path


def problems_of(root: Path, source: str) -> list[str]:
    path = root / "packs" / "language" / "demo" / "demo.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return [problem.split(": ", 1)[1] for problem in checker.problems_in(path)]


def test_the_repository_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main([]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("source", "code"),
    [
        ("def f(text, strict=False):\n    return text\n", "TYS101"),
        ("def f() -> tuple[str, int, bool]:\n    return '', 1, True\n", "TYS102"),
        ("def f() -> tuple[str, int, bool, bool] | None:\n    return None\n", "TYS102"),
        (
            "type Entry = tuple[str, int, bool]\n\n\ndef f() -> Entry:\n    return '', 1, True\n",
            "TYS102",
        ),
        (
            "class Reader:\n"
            "    def read(self) -> tuple[str, int, bool]:\n"
            "        return '', 1, True\n",
            "TYS102",
        ),
        ("def f(*, retries=3):\n    return retries\n", "TYS103"),
        ("def f(text, *, timeout_seconds=-0.5):\n    return text\n", "TYS103"),
        ("def f(fetch):\n    return fetch(max_items=50)\n", "TYS103"),
        ("CLIENT = Client(timeout=30)\n", "TYS103"),
        ("class Reader:\n    client = Client(retries=3)\n", "TYS103"),
        ("@retry(attempts=3)\ndef f():\n    return 1\n", "TYS103"),
        (
            "def f(state):\n    return state.kind == 'a' or state.kind in ('b', 'c')\n",
            "TYS104",
        ),
        ("def f(kind):\n    return 'a' == kind or 'b' == kind or 'c' != kind\n", "TYS104"),
        (
            "def f(kind):\n"
            "    match kind:\n"
            "        case 'a' | 'b':\n            return 1\n"
            "        case 'c':\n            return 2\n"
            "    return 0\n",
            "TYS104",
        ),
        (
            "def f(last):\n"
            "    if last == 'ones':\n        return 1\n"
            "    if last in ('tens', 'scale'):\n        return 2\n"
            "    return 0\n",
            "TYS104",
        ),
        (
            "def f(words):\n"
            "    for word in words:\n"
            "        a = b = c = d = e = f = g = h = i = j = k = word\n"
            "    return a\n",
            "TYS105",
        ),
        (
            "def f(x):\n"
            "    if x == 0:\n        return 0\n"
            "    elif x == 1:\n        return 1\n"
            "    elif x == 2:\n        return 2\n"
            "    elif x == 10:\n        return 10\n"
            "    elif x == 100:\n        return 100\n"
            "    return None\n",
            "TYS106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if part['k{n}']:\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "TYS106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if part.get('k{n}'):\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "TYS106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if 'k{n}' in part:\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "TYS106",
        ),
        (
            "def f(part):\n"
            + "".join(f"    if 'k{n}' not in part:\n        return {n % 2}\n" for n in range(5))
            + "    return None\n",
            "TYS106",
        ),
        (
            "def f(part):\n"
            + "".join(
                f"    if part.get('k') == {n}:\n        return {n % 2}\n"
                for n in (0, 1, 2, 10, 100)
            )
            + "    return None\n",
            "TYS106",
        ),
        ("TWELVE = 12\n", "TYS108"),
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
        "def f() -> tuple[int, int, int]:\n    return 1, 2, 0\n",
        "type RGB = tuple[int, int, int]\n\n\ndef f() -> RGB:\n    return 1, 2, 0\n",
        "def _f() -> tuple[str, int, bool]:\n    return '', 1, True\n",
        "def f():\n"
        "    def g() -> tuple[str, int, bool]:\n"
        "        return '', 1, True\n"
        "    return g\n",
        "def retry():\n    return 3\n",
        "def f(months):\n    return months * 12\n",
        "def f(pixels):\n    red, green, blue = pixels[:3]\n    return red\n",
        "DEFAULT_RETRIES = 3\n\n\ndef f(*, retries=DEFAULT_RETRIES):\n    return retries\n",
        "def f(fetch):\n    return fetch(page=3)\n",
        "def f() -> tuple[int, ...]:\n    return (1, 2, 0)\n",
        "MONTHS_PER_YEAR = 12\n\n\ndef f(months):\n    return months * MONTHS_PER_YEAR\n",
        "def f(value):\n    return value * 100 + 10 - 2 * -1 + 0\n",
        "HUNDRED = 'hundred'\n",
        "def f(x):\n    if x == 0:\n        return 0\n    return 1 if x == 'a' else 2\n",
        "def f(text, strict=False):  # noqa: TYS101 -- mirrors the service query\n"
        "    return text\n",
        "def f(a, b, c, d, e, g, h):  # noqa: PLR0913 -- mirrors the service query\n    return a\n",
        "def f(found):\n    return 'a' in found or 'b' in found or 'c' in found\n",
        "def f(a, b):\n    return a.kind == 'x' or b.kind == 'y' or a.name == 'z'\n",
        "LIMIT = 3\nCLIENT = Client(timeout=LIMIT)\n",
    ],
)
def test_shapes_inside_the_rules_or_excused_with_a_reason_pass(rooted: Path, source: str) -> None:
    assert problems_of(rooted, source) == []


def test_a_noqa_only_excuses_the_codes_it_names(rooted: Path) -> None:
    source = "def f(text, strict=False):  # noqa: TYS102 -- wrong code\n    return text\n"
    assert [problem.split(" ", 1)[0] for problem in problems_of(rooted, source)] == ["TYS101"]


def test_a_failure_is_printed_and_fails_the_run(
    rooted: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = rooted / "packs" / "language" / "demo"
    source = project / "src" / "tystio" / "packs" / "demo"
    source.mkdir(parents=True)
    (project / "pyproject.toml").write_text("", encoding="utf-8")
    (source / "rates.py").write_text("def f(*, retries=3):\n    return retries\n", encoding="utf-8")
    assert checker.main([]) == 1
    assert "TYS103 f: the default of retries is a bare number" in capsys.readouterr().err


def test_a_private_module_may_return_a_tuple_of_mixed_kinds(rooted: Path) -> None:
    path = rooted / "packs" / "language" / "demo" / "_walk.py"
    path.parent.mkdir(parents=True)
    path.write_text("def f() -> tuple[str, int, bool]:\n    return '', 1, True\n", "utf-8")
    assert list(checker.problems_in(path)) == []


def test_a_nested_function_is_reported_once(rooted: Path) -> None:
    source = (
        "def outer(items):\n"
        "    def inner(kind):\n"
        "        return kind == 'a' or kind == 'b' or kind == 'c'\n"
        "    return inner\n"
    )
    assert [problem.split(" ", 1)[0] for problem in problems_of(rooted, source)] == ["TYS104"]


def test_the_core_keeps_the_state_and_branch_rules_only(rooted: Path) -> None:
    core = rooted / "src" / "tystio" / "agent" / "x.py"
    core.write_text(
        "def f(kind, a=1, *, retries=3) -> tuple[str, int, bool]:\n"
        "    return kind == 'a' or kind == 'b' or kind == 'c' or 12\n",
        encoding="utf-8",
    )
    found = checker.problems()
    assert len(found) == 1 and "TYS104" in found[0]
