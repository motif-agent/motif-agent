from pathlib import Path

import pytest

import set_version

ROOT = Path(__file__).resolve().parents[2]
CORE = """[project]
name = "motif-agent"
version = "1.0.0"
dependencies = ["motif-viewer>=0.2,<0.3"]

[project.optional-dependencies]
ko = ["motif-pack-ko==1.0.0"]
all = ["motif-pack-ko==1.0.0", "motif-pack-dart==1.0.0"]
sql = ["sqlglot>=30,<31"]

[tool.mypy]
python_version = "3.12"
"""
PACK = """[project]
name = "motif-pack-{name}"
version = "1.0.0"
dependencies = ["motif-agent==1.0.0"{extra}]
"""


def workspace(root: Path, *, dart: str = "") -> Path:
    (root / "pyproject.toml").write_text(CORE, encoding="utf-8")
    for group, name, extra in (("language", "ko", ""), ("integration", "dart", dart)):
        folder = root / "packs" / group / name
        folder.mkdir(parents=True)
        (folder / "pyproject.toml").write_text(PACK.format(name=name, extra=extra), "utf-8")
    return root


def test_the_repository_versions_and_pins_agree() -> None:
    assert set_version.version_problems(ROOT) == []


def test_setting_a_version_rewrites_every_version_and_pin(tmp_path: Path) -> None:
    root = workspace(tmp_path, dart=', "httpx2>=2,<3"')
    assert set_version.main(["1.2.0rc1", "--root", str(root), "--no-lock"]) == 0
    core = (root / "pyproject.toml").read_text(encoding="utf-8")
    dart = (root / "packs" / "integration" / "dart" / "pyproject.toml").read_text("utf-8")
    assert 'version = "1.2.0rc1"' in core and 'python_version = "3.12"' in core
    assert core.count("==1.2.0rc1") == 3 and "==1.0.0" not in core
    assert 'dependencies = ["motif-agent==1.2.0rc1", "httpx2>=2,<3"]' in dart
    assert set_version.version_problems(root) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('version = "1.0.0"\ndep', 'version = "1.0.1"\ndep', "version 1.0.1 differs"),
        ('"motif-agent==1.0.0"', '"motif-agent>=1.0"', "must pin ==1.0.0"),
        ('"motif-agent==1.0.0"', '"httpx2>=2"', "must depend on motif-agent==1.0.0"),
    ],
)
def test_a_pack_that_drifts_from_the_core_is_reported(
    tmp_path: Path, old: str, new: str, problem: str
) -> None:
    root = workspace(tmp_path)
    path = root / "packs" / "language" / "ko" / "pyproject.toml"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    [reported] = set_version.version_problems(root)
    assert reported.startswith("packs/language/ko/pyproject.toml: ") and problem in reported


def test_a_core_extra_with_a_loose_pin_is_reported(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    path = root / "pyproject.toml"
    path.write_text(
        CORE.replace('ko = ["motif-pack-ko==1.0.0"]', 'ko = ["motif-pack-ko"]'), "utf-8"
    )
    assert set_version.version_problems(root) == [
        "pyproject.toml: 'motif-pack-ko' must pin ==1.0.0"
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
