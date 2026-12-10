import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

import new_pack
import set_version
import workspace

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for name in ("pyproject.toml", "LICENSE"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    for project in workspace.pack_projects(ROOT):
        target = tmp_path / project.directory.relative_to(ROOT)
        target.mkdir(parents=True)
        shutil.copyfile(project.directory / "pyproject.toml", target / "pyproject.toml")
    return tmp_path


def test_a_new_pack_is_scaffolded_and_registered_with_the_core(
    copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert new_pack.main(["acme", "--group", "domain", "--root", str(copy), "--no-lock"]) == 0
    project = copy / "packs" / "domain" / "acme"
    source = project / "src" / "motif" / "packs" / "acme"
    assert (project / "README.md").is_file() and (source / "py.typed").is_file()
    assert (project / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    root = tomllib.loads((copy / "pyproject.toml").read_text(encoding="utf-8"))
    pack = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = root["project"]["version"]
    pin = f"motif-pack-acme=={version}"
    assert pack["name"] == "motif-pack-acme" and pack["version"] == version
    assert pack["dependencies"] == [f"motif-agent=={version}"]
    assert pack["entry-points"] == {"motif.packs": {"acme": "motif.packs.acme:pack"}}
    assert root["project"]["optional-dependencies"]["acme"] == [pin]
    assert root["project"]["optional-dependencies"]["all"][-1] == pin
    assert root["tool"]["uv"]["sources"]["motif-pack-acme"] == {"workspace": True}
    assert root["dependency-groups"]["dev"][-1] == "motif-pack-acme"
    assert root["tool"]["mypy"]["mypy_path"][-1] == "packs/domain/acme/src"
    assert set_version.version_problems(copy) == []
    monkeypatch.syspath_prepend(str(project / "src"))
    readme = (project / "README.md").read_text(encoding="utf-8")
    assert "acme domain pack for [motif-agent](https://github.com" in readme
    assert pack["description"] == "acme domain pack for motif-agent"
    test = (project / "tests" / "test_acme_tools.py").read_text(encoding="utf-8")
    namespace: dict[str, Any] = {}
    try:
        exec(compile(test, "test_acme_tools.py", "exec"), namespace)
        namespace["test_the_pack_declares_its_name_group_and_codes"]()
    finally:
        sys.modules.pop("motif.packs.acme", None)
    assert namespace["acme"].pack.group == "domain"
    glossary = (project / "tests" / "test_acme_glossary.py").read_text(encoding="utf-8")
    assert (source / "glossary.py").is_file() and "glossary.AVOID" in glossary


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
    source = copy / "packs" / group / name / "src" / "motif" / "packs" / name
    assert declared in (source / "__init__.py").read_text(encoding="utf-8")
    assert (source / "glossary.py").exists() is glossary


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
    before = (copy / "pyproject.toml").read_text(encoding="utf-8")
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 1
    assert problem in capsys.readouterr().err
    assert (copy / "pyproject.toml").read_text(encoding="utf-8") == before


def test_a_title_and_summary_describe_the_pack(copy: Path) -> None:
    arguments = ["acme", "--group", "domain", "--title", "Acme", "--summary", "Acme invoices"]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 0
    project = copy / "packs" / "domain" / "acme"
    pack = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert pack["description"] == "Acme domain pack for motif-agent: Acme invoices"
    assert "): Acme invoices." in (project / "README.md").read_text(encoding="utf-8")


def test_a_root_pyproject_without_pack_entries_is_refused() -> None:
    with pytest.raises(ValueError, match="cannot find the pack extras"):
        new_pack.registered("[project]\n", "acme", "domain", "1.0.0")
    with pytest.raises(ValueError, match="already has an extra named 'sql'"):
        new_pack.registered('sql = ["sqlglot"]\n', "sql", "domain", "1.0.0")


def test_quotes_in_a_title_or_summary_are_escaped_in_the_pyproject(copy: Path) -> None:
    summary = 'reads "kanji" and C:\\fonts'
    arguments = ["sw", "--group", "language", "--title", 'The "sw"', "--summary", summary]
    assert new_pack.main([*arguments, "--root", str(copy), "--no-lock"]) == 0
    project = copy / "packs" / "language" / "sw"
    pack = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert pack["description"] == f'The "sw" language pack for motif-agent: {summary}'
    assert f"): {summary}." in (project / "README.md").read_text(encoding="utf-8")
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


def test_a_shared_pack_sets_the_flag_and_links_the_shared_code(
    copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["sw", "--group", "language", "--shared", "--root", str(copy), "--no-lock"]
    assert new_pack.main(arguments) == 0
    project = copy / "packs" / "language" / "sw"
    settings = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert settings["tool"]["motif"] == {"shared": True}
    assert settings["tool"]["pytest"]["ini_options"]["pythonpath"] == ["tests/shared"]
    shared = copy / "packs" / "_shared"
    links = {
        project / "src" / "motif" / "packs" / "sw" / "_shared": shared / "code",
        project / "tests" / "shared": shared / "tests",
    }
    for link, target in links.items():
        assert link.is_symlink() and link.resolve() == target.resolve()
        assert not link.readlink().is_absolute()
    assert "check_shared.py" in capsys.readouterr().out


def test_a_pack_without_shared_has_no_flag_and_no_links(copy: Path) -> None:
    assert new_pack.main(["sw", "--group", "language", "--root", str(copy), "--no-lock"]) == 0
    project = copy / "packs" / "language" / "sw"
    settings = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert "motif" not in settings.get("tool", {})
    assert "pythonpath" not in settings["tool"]["pytest"]["ini_options"]
    assert not (project / "tests" / "shared").is_symlink()
