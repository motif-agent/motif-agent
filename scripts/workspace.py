"""Where the core and each pack keep their sources and tests in the workspace."""

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK_PROJECTS = "packs/*/*"
CORE_SOURCE = Path("src") / "motif"


@dataclass(frozen=True)
class PackProject:
    """One distribution under packs/<group>/<name>/ with src/ and tests/."""

    directory: Path

    @property
    def group(self) -> str:
        return self.directory.parent.name

    @property
    def name(self) -> str:
        return self.directory.name

    @property
    def motif(self) -> Path:
        return self.directory / "src" / "motif"

    @property
    def source(self) -> Path:
        return self.motif / "packs" / self.name

    @property
    def tests(self) -> Path:
        return self.directory / "tests"


def pack_projects(root: Path = ROOT) -> tuple[PackProject, ...]:
    """Pack projects in path order; a folder counts once it has a pyproject.toml."""
    return tuple(
        PackProject(directory)
        for directory in sorted(root.glob(PACK_PROJECTS))
        if (directory / "pyproject.toml").is_file()
    )


def motif_roots(root: Path = ROOT, core: Path | None = None) -> tuple[Path, ...]:
    """Every folder that holds a part of the motif namespace, the core first."""
    return (root / CORE_SOURCE if core is None else core, *(p.motif for p in pack_projects(root)))


def pack_sources(root: Path = ROOT, core: Path | None = None) -> tuple[tuple[str, Path], ...]:
    """Each pack's name and source folder, wherever under the motif roots it lives."""
    return tuple(
        (directory.name, directory)
        for motif in motif_roots(root, core)
        if (motif / "packs").is_dir()
        for directory in sorted((motif / "packs").iterdir())
        if directory.is_dir() and directory.name != "__pycache__"
    )


def motif_relative(path: Path, root: Path = ROOT, core: Path | None = None) -> str | None:
    """The path below its motif root, such as ``packs/ko/text.py``, or None outside them."""
    for motif in motif_roots(root, core):
        if path.is_relative_to(motif):
            return path.relative_to(motif).as_posix()
    return None
