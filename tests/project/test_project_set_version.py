from pathlib import Path

import pytest

import set_version

ROOT = Path(__file__).resolve().parents[2]
CORE = """[project]
name = "tystio-agent"
version = "1.0.0"
dependencies = ["tystio-viewer>=0.3,<0.4"]

[project.optional-dependencies]
ko = []
dart = ["httpx2>=2,<3"]
all = ["httpx2>=2,<3"]

[dependency-groups]
dev = ["pytest>=8.0"]

[tool.mypy]
python_version = "3.12"
"""
PACK = """[tool.pytest.ini_options]
addopts = "--strict-markers"
"""


def workspace(root: Path) -> Path:
    (root / "pyproject.toml").write_text(CORE, encoding="utf-8")
    for group, name in (("language", "ko"), ("integration", "dart")):
        folder = root / "packs" / group / name
        folder.mkdir(parents=True)
        (folder / "pyproject.toml").write_text(PACK, "utf-8")
    return root


def test_the_repository_has_one_version_and_no_pack_distribution() -> None:
    assert set_version.version_problems(ROOT) == []


def test_setting_a_version_rewrites_only_the_project_version(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    assert set_version.main(["1.2.0rc1", "--root", str(root), "--no-lock"]) == 0
    core = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert core == CORE.replace('version = "1.0.0"', 'version = "1.2.0rc1"')
    assert (root / "packs" / "language" / "ko" / "pyproject.toml").read_text("utf-8") == PACK
    assert set_version.version_problems(root) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("ko = []", 'ko = ["motif-pack-ko==1.0.0"]'),
        ('dev = ["pytest>=8.0"]', 'dev = ["pytest>=8.0", "motif-pack-ko"]'),
        ('dependencies = ["tystio-viewer', 'dependencies = ["motif-pack-ko", "tystio-viewer'),
    ],
)
def test_a_requirement_on_a_pack_distribution_is_reported(
    tmp_path: Path, old: str, new: str
) -> None:
    root = workspace(tmp_path)
    path = root / "pyproject.toml"
    path.write_text(CORE.replace(old, new), "utf-8")
    [reported] = set_version.version_problems(root)
    assert reported.startswith("pyproject.toml: 'motif-pack-ko")
    assert "packs ship in tystio-packs" in reported


def test_a_pack_with_a_project_table_is_reported(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    path = root / "packs" / "language" / "ko" / "pyproject.toml"
    path.write_text('[project]\nname = "motif-pack-ko"\n' + PACK, "utf-8")
    assert set_version.version_problems(root) == [
        "packs/language/ko/pyproject.toml: has a [project] table; a pack is not a distribution"
    ]


def test_a_version_that_is_not_a_release_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    assert set_version.main(["v1", "--root", str(root), "--no-lock"]) == 1
    assert "not a release version" in capsys.readouterr().err
    path = root / "pyproject.toml"
    path.write_text(CORE.replace('version = "1.0.0"', 'version = "next"'), "utf-8")
    assert "is not a release version" in set_version.version_problems(root)[0]
    with pytest.raises(ValueError, match="has no version line"):
        set_version.rewritten("[project]\n", "1.0.0")


def test_a_version_is_set_and_checked_where_the_guide_and_readme_state_it(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    (root / "README.md").write_text("pip install tystio-agent==1.0.0\n", encoding="utf-8")
    site = root / "guide" / "site"
    site.mkdir(parents=True)
    (site / "home.html").write_text(
        "<code>pip install 'tystio-agent[ko]==0.9.0'</code>\n<span>Guide for v0.9.0</span>\n",
        encoding="utf-8",
    )
    assert set_version.version_problems(root) == [
        "guide/site/home.html:1: states 'tystio-agent[ko]==0.9.0'; the version is 1.0.0",
        "guide/site/home.html:2: states 'v0.9.0'; the version is 1.0.0",
    ]
    assert set_version.main(["2.0.0", "--root", str(root), "--no-lock"]) == 0
    assert (site / "home.html").read_text(encoding="utf-8") == (
        "<code>pip install 'tystio-agent[ko]==2.0.0'</code>\n<span>Guide for v2.0.0</span>\n"
    )
    assert (root / "README.md").read_text(encoding="utf-8") == "pip install tystio-agent==2.0.0\n"


def test_a_release_candidate_tag_in_the_guide_is_read_and_rewritten(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    site = root / "guide" / "site"
    site.mkdir(parents=True)
    (site / "home.html").write_text("<span>Guide for v0.9.0rc2</span>\n", encoding="utf-8")
    assert set_version.version_problems(root) == [
        "guide/site/home.html:1: states 'v0.9.0rc2'; the version is 1.0.0",
    ]
    assert set_version.main(["1.1.0rc1", "--root", str(root), "--no-lock"]) == 0
    assert (site / "home.html").read_text(encoding="utf-8") == "<span>Guide for v1.1.0rc1</span>\n"
    assert set_version.version_problems(root) == []


PACKS = """[project]
name = "tystio-packs"
version = "1.0.0"
dependencies = ["tystio-agent==1.0.0"]
"""


def test_the_packs_distribution_follows_the_core_version(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    core = root / "pyproject.toml"
    core.write_text(CORE.replace("ko = []", 'ko = ["tystio-packs[ko]==1.0.0"]'), "utf-8")
    packs = root / "packs" / "pyproject.toml"
    packs.write_text(PACKS, encoding="utf-8")
    assert set_version.main(["1.1.0", "--root", str(root), "--no-lock"]) == 0
    assert packs.read_text(encoding="utf-8") == PACKS.replace("1.0.0", "1.1.0")
    assert 'ko = ["tystio-packs[ko]==1.1.0"]' in core.read_text(encoding="utf-8")
    packs.write_text(PACKS.replace('version = "1.0.0"', 'version = "0.9.0"'), "utf-8")
    assert set_version.version_problems(root) == [
        "packs/pyproject.toml:4: states 'tystio-agent==1.0.0'; the version is 1.1.0",
        "packs/pyproject.toml: version '0.9.0' differs from 1.1.0",
    ]
