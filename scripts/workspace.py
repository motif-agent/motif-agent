"""Where the core and each pack keep their sources, tests and settings in the repository."""

import os
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACK_PROJECTS = "packs/*/*"
CORE_SOURCE = Path("src") / "tystio"
SHARED = Path("packs") / "_shared"
SHARED_TYSTIO = SHARED / "src" / "tystio"
SHARED_SOURCE = SHARED_TYSTIO / "packs" / "_shared"
PACKS_PYPROJECT = Path("packs") / "pyproject.toml"
GLOSSARY_GROUPS = frozenset({"locale", "domain", "governance"})
RULE_TABLE_HEADER = ("| 코드 | 대상 | 실패 조건 |", "|---|---|---|")
REQUIREMENT_NAME = re.compile(r"\s*([A-Za-z0-9._-]+)")


def pyproject(root: Path = ROOT) -> dict[str, Any]:
    """The root ``pyproject.toml``: the one place every script reads it from."""
    loaded: dict[str, Any] = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return loaded


def pack_extras(root: Path = ROOT) -> dict[str, list[str]]:
    """The extras of ``tystio-packs`` in packs/pyproject.toml; empty when the packs are absent."""
    path = root / PACKS_PYPROJECT
    if not path.is_file():
        return {}
    found: dict[str, list[str]] = tomllib.loads(path.read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]
    return found


def requirement_name(requirement: str) -> str | None:
    """The lower-case distribution name a requirement starts with; ``None`` when it names none."""
    found = REQUIREMENT_NAME.match(requirement)
    return None if found is None else found.group(1).lower()


@dataclass(frozen=True)
class PackProject:
    """One pack under packs/<group>/<name>/ with src/, tests/ and a pyproject.toml of settings."""

    directory: Path

    @property
    def group(self) -> str:
        return self.directory.parent.name

    @property
    def name(self) -> str:
        return self.directory.name

    @property
    def tystio(self) -> Path:
        return self.directory / "src" / "tystio"

    @property
    def source(self) -> Path:
        return self.tystio / "packs" / self.name

    @property
    def tests(self) -> Path:
        return self.directory / "tests"

    def settings(self) -> dict[str, Any]:
        """The ``[tool.tystio]`` table of the pack's pyproject.toml; empty when it has none."""
        text = (self.directory / "pyproject.toml").read_text(encoding="utf-8")
        found: dict[str, Any] = tomllib.loads(text).get("tool", {}).get("tystio", {})
        return found

    @property
    def shared(self) -> bool:
        """The pack uses packs/_shared: ``[tool.tystio] shared = true``."""
        return self.settings().get("shared") is True

    @property
    def packs(self) -> tuple[str, ...]:
        """The lower-layer packs it may import: ``[tool.tystio] packs = [...]``."""
        return tuple(self.settings().get("packs", ()))


def pack_projects(root: Path = ROOT) -> tuple[PackProject, ...]:
    """Pack projects in path order; a folder counts once it has a pyproject.toml."""
    return tuple(
        PackProject(directory)
        for directory in sorted(root.glob(PACK_PROJECTS))
        if (directory / "pyproject.toml").is_file()
    )


def tystio_roots(root: Path = ROOT, core: Path | None = None) -> tuple[Path, ...]:
    """Every folder that holds a part of the tystio namespace: the core, the packs, shared code."""
    found = (root / CORE_SOURCE if core is None else core, *(p.tystio for p in pack_projects(root)))
    shared = root / SHARED_TYSTIO
    return (*found, shared) if shared.is_dir() else found


def pack_sources(root: Path = ROOT) -> tuple[tuple[str, Path], ...]:
    """Each pack's name and its source folder, src/tystio/packs/<name>, in path order."""
    return tuple((project.name, project.source) for project in pack_projects(root))


def pack_code(root: Path = ROOT) -> tuple[Path, ...]:
    """Every folder of pack source: each pack's, then the shared code, tystio.packs._shared."""
    shared = root / SHARED_SOURCE
    folders = tuple(source for _, source in pack_sources(root))
    return (*folders, shared) if shared.is_dir() else folders


def shared_links(project: PackProject, root: Path = ROOT) -> dict[Path, Path]:
    """The link to the shared test helpers that a pack using packs/_shared keeps."""
    return {project.tests / "shared": root / SHARED / "tests"}


def link_shared(project: PackProject, root: Path = ROOT) -> None:
    """Make or repair the relative links to packs/_shared; a real file or folder is left alone."""
    for path, target in shared_links(project, root).items():
        if path.is_symlink():
            path.unlink()
        elif path.exists():
            continue
        path.symlink_to(os.path.relpath(target, path.parent), target_is_directory=True)


def tystio_relative(path: Path, root: Path = ROOT, core: Path | None = None) -> str | None:
    """The path below its tystio root, such as ``packs/ko/text.py``, or None outside them."""
    for tystio in tystio_roots(root, core):
        if path.is_relative_to(tystio):
            return path.relative_to(tystio).as_posix()
    return None


@dataclass(frozen=True)
class Rule:
    """One row of a checker's table in CONTRIBUTING.ko.md section 14."""

    code: str
    target: str
    failure: str


def rule_table(rules: Iterable[Rule]) -> str:
    """The Markdown table that ``--table`` prints and CONTRIBUTING.ko.md section 14 holds."""
    rows = (f"| `{rule.code}` | {rule.target} | {rule.failure} |" for rule in rules)
    return "\n".join((*RULE_TABLE_HEADER, *rows))
