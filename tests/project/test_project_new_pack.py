import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

import new_pack
import set_version
import workspace

REQUIRES_PACKS = pytest.mark.skipif(
    not workspace.pack_projects(Path(__file__).resolve().parents[2]),
    reason="no packs/ in this repository",
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    shutil.copyfile(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    (tmp_path / "packs").mkdir()
    shutil.copyfile(ROOT / "packs" / "pyproject.toml", tmp_path / "packs" / "pyproject.toml")
    for project in workspace.pack_projects(ROOT):
        target = tmp_path / project.directory.relative_to(ROOT)
        target.mkdir(parents=True)
        shutil.copyfile(project.directory / "pyproject.toml", target / "pyproject.toml")
    return tmp_path


@REQUIRES_PACKS
def test_a_new_pack_is_scaffolded_and_built_into_the_core(
    copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = tomllib.loads((copy / "packs" / "pyproject.toml").read_text(encoding="utf-8"))
    assert new_pack.main(["acme", "--group", "domain", "--root", str(copy), "--no-lock"]) == 0
    project = copy / "packs" / "domain" / "acme"
    source = project / "src" / "tystio" / "packs" / "acme"
    assert (project / "README.md").is_file() and (source / "py.typed").is_file()
    assert not (project / "LICENSE").exists()
    root = tomllib.loads((copy / "pyproject.toml").read_text(encoding="utf-8"))
    packs = tomllib.loads((copy / "packs" / "pyproject.toml").read_text(encoding="utf-8"))
    settings = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert set(settings) == {"tool"} and set(settings["tool"]) == {"pytest"}
    version = root["project"]["version"]
    core_extras = root["project"]["optional-dependencies"]
    assert core_extras["acme"] == [f"tystio-packs[acme]=={version}"]
    assert list(core_extras)[-2:] == ["acme", "all"]
    meta = packs["project"]
    extras = meta["optional-dependencies"]
    assert extras["acme"] == [] and list(extras)[-2:] == ["acme", "all"]
    assert extras["all"] == before["project"]["optional-dependencies"]["all"]
    assert list(meta["entry-points"]["tystio.packs"].items())[-1] == (
        "acme",
        "tystio.packs.acme:pack",
    )
    assert "entry-points" not in root["project"]
    wheel = packs["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"][-1] == "domain/acme/src/tystio"
    assert wheel["dev-mode-dirs"][-1] == "domain/acme/src"
    sdist = packs["tool"]["hatch"]["build"]["targets"]["sdist"]
    assert sdist["only-include"][-1] == "domain/acme"
    assert root["tool"]["mypy"]["mypy_path"][-1] == "packs/domain/acme/src"
    assert set_version.version_problems(copy) == []
    monkeypatch.syspath_prepend(str(project / "src"))
    readme = (project / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("# tystio.packs.acme\n")
    assert "acme domain pack for [tystio-agent](https://github.com" in readme
    assert "ships in `tystio-packs`; the `acme` extra" in readme
    test = (project / "tests" / "test_acme_tools.py").read_text(encoding="utf-8")
    namespace: dict[str, Any] = {}
    try:
        exec(compile(test, "test_acme_tools.py", "exec"), namespace)
        namespace["test_the_pack_declares_its_name_group_and_codes"]()
    finally:
        sys.modules.pop("tystio.packs.acme", None)
    assert namespace["acme"].pack.group == "domain"
    glossary = (project / "tests" / "test_acme_glossary.py").read_text(encoding="utf-8")
    assert (source / "glossary.py").is_file() and "glossary.AVOID" in glossary


@REQUIRES_PACKS
@pytest.mark.parametrize(
    ("arguments", "declared", "glossary"),
    [
        (["sw", "--group", "language"], 'languages=["sw"]', False),
        (
            ["tz", "--group", "locale", "--languages", "sw"],
            'locales=["TZ"], languages=["sw"]',
            True,
        ),
    ],
)
def test_language_and_locale_packs_declare_their_codes(
    copy: Path, arguments: list[str], declared: str, glossary: bool
) -> None:
    name, _, group = arguments[:3]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 0
    source = copy / "packs" / group / name / "src" / "tystio" / "packs" / name
    assert declared in (source / "__init__.py").read_text(encoding="utf-8")
    assert (source / "glossary.py").exists() is glossary


@REQUIRES_PACKS
@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        (["ko", "--group", "language"], "the pack 'ko' already exists"),
        (["acme", "--group", "tier"], "group: 'tier' must be one of"),
        (["Acme", "--group", "domain"], "pack: sdk/naming.py: pack: 'Acme'"),
        (["pii", "--group", "domain"], "is the name of a standard block"),
        (["tz", "--group", "locale"], "a locale pack names the languages it serves"),
    ],
)
def test_a_name_or_group_outside_the_rules_is_refused(
    copy: Path, capsys: pytest.CaptureFixture[str], arguments: list[str], problem: str
) -> None:
    projects = (copy / "pyproject.toml", copy / "packs" / "pyproject.toml")
    before = [path.read_text(encoding="utf-8") for path in projects]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 1
    assert problem in capsys.readouterr().err
    assert [path.read_text(encoding="utf-8") for path in projects] == before


@REQUIRES_PACKS
def test_a_title_and_summary_describe_the_pack(copy: Path) -> None:
    arguments = ["acme", "--group", "domain", "--title", "Acme", "--summary", "Acme invoices"]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 0
    readme = (copy / "packs" / "domain" / "acme" / "README.md").read_text(encoding="utf-8")
    assert "Acme domain pack for [tystio-agent](" in readme
    assert "): Acme invoices." in readme


def test_a_pyproject_without_pack_entries_is_refused() -> None:
    with pytest.raises(ValueError, match="cannot find \\[project.optional-dependencies\\]"):
        new_pack.registered("[project]\n", "acme", "domain", "1.0.0")
    with pytest.raises(ValueError, match="cannot find the all extra"):
        new_pack.registered_in_packs(
            "\n[project.optional-dependencies]\nsql = []\n", "acme", "domain"
        )
    text = '\n[project.optional-dependencies]\nall = []\n\n[project.entry-points."tystio.packs"]\n'
    with pytest.raises(ValueError, match="cannot find packages under"):
        new_pack.registered_in_packs(
            text + "\n[tool.hatch.build.targets.wheel]\n", "acme", "domain"
        )
    with pytest.raises(ValueError, match="cannot find mypy_path under"):
        new_pack.registered(
            "\n[project.optional-dependencies]\nall = []\n\n[tool.mypy]\n", "acme", "domain", "1"
        )
    with pytest.raises(ValueError, match="already has an extra or entry point named 'sql'"):
        new_pack.registered('sql = ["sqlglot"]\n', "sql", "domain", "1.0.0")


@REQUIRES_PACKS
def test_quotes_in_a_title_or_summary_reach_the_readme_as_written(copy: Path) -> None:
    summary = 'reads "kanji" and C:\\fonts'
    arguments = ["sw", "--group", "language", "--title", 'The "sw"', "--summary", summary]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 0
    readme = (copy / "packs" / "language" / "sw" / "README.md").read_text(encoding="utf-8")
    assert 'The "sw" language pack for [tystio-agent](' in readme
    assert f"): {summary}." in readme
    assert set_version.version_problems(copy) == []


@pytest.mark.parametrize(("option", "field"), [("--title", "title"), ("--summary", "summary")])
def test_a_title_or_summary_of_several_lines_is_refused_before_anything_is_written(
    copy: Path, capsys: pytest.CaptureFixture[str], option: str, field: str
) -> None:
    before = (copy / "pyproject.toml").read_text(encoding="utf-8")
    arguments = ["sw", "--group", "language", option, "one\ntwo"]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 1
    problem = f"scripts/new_pack.py: {field}: must be one line of text without control characters"
    assert problem in capsys.readouterr().err
    assert (copy / "pyproject.toml").read_text(encoding="utf-8") == before
    assert not (copy / "packs" / "language" / "sw").exists()


@REQUIRES_PACKS
def test_a_shared_pack_sets_the_flag_and_links_the_shared_code(
    copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["sw", "--group", "language", "--shared", "--root", str(copy), "--no-lock"]
    assert new_pack.main(arguments) == 0
    project = copy / "packs" / "language" / "sw"
    settings = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert settings["tool"]["tystio"] == {"shared": True}
    assert settings["tool"]["pytest"]["ini_options"]["pythonpath"] == ["tests/shared"]
    shared = copy / "packs" / "_shared"
    assert not (project / "src" / "tystio" / "packs" / "sw" / "_shared").exists()
    links = {project / "tests" / "shared": shared / "tests"}
    for link, target in links.items():
        assert link.is_symlink() and link.resolve() == target.resolve()
        assert not link.readlink().is_absolute()
    assert "check_shared.py" in capsys.readouterr().out


@REQUIRES_PACKS
def test_a_pack_without_shared_has_no_flag_and_no_links(copy: Path) -> None:
    assert new_pack.main(["sw", "--group", "language", "--root", str(copy), "--no-lock"]) == 0
    project = copy / "packs" / "language" / "sw"
    settings = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert "tystio" not in settings.get("tool", {})
    assert "pythonpath" not in settings["tool"]["pytest"]["ini_options"]
    assert not (project / "tests" / "shared").is_symlink()
