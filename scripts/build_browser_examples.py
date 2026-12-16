import argparse
import asyncio
import importlib
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

import motif.agent
import motif.viewer
from motif.agent.devtools.app import AgentApp
from motif.agent.devtools.manifest import build_manifest
from motif.viewer.page import viewer_html

ROOT = Path(__file__).resolve().parents[1]
BROWSER = ROOT / "examples" / "browser"
SHARED_FILES = ("devtools.js",)
BUNDLED_SUFFIXES = frozenset({".py", ".html", ".typed"})
APP_MODULES = {"flight_claim": "flight", "yearend": "yearend"}


def project_version() -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version: str = project["version"]
    return version


def package_sources(*packages: Any) -> dict[str, str]:
    sources: dict[str, str] = {}
    for package in packages:
        folder = Path(package.__file__).parent
        base = folder.parents[len(package.__name__.split(".")) - 1]
        for path in sorted(folder.rglob("*")):
            if (
                path.is_file()
                and path.suffix in BUNDLED_SUFFIXES
                and "__pycache__" not in path.parts
            ):
                sources[path.relative_to(base).as_posix()] = path.read_text(encoding="utf-8")
    return sources


def example_manifest(name: str, version: str) -> dict[str, Any]:
    sys.path.insert(0, str(BROWSER / name))
    try:
        module = importlib.import_module(APP_MODULES[name])
        app: AgentApp = module.viewer_app()
        try:
            manifest = build_manifest(app)
        finally:
            asyncio.run(app.runtime.aclose())
    finally:
        sys.path.remove(str(BROWSER / name))
    manifest["version"] = version
    return manifest


def built_files(name: str) -> dict[str, str]:
    if name not in APP_MODULES:
        raise ValueError(
            f"scripts/build_browser_examples.py: {name}: is not one of {sorted(APP_MODULES)}"
        )
    folder = BROWSER / name
    version = project_version()
    app_file = folder / f"{APP_MODULES[name]}.py"
    files = {
        "index.html": (folder / "index.html").read_text(encoding="utf-8"),
        "viewer.html": viewer_html(),
        "app_src.json": json.dumps(
            {app_file.name: app_file.read_text(encoding="utf-8")}, ensure_ascii=False
        ),
        "motif_src.json": json.dumps(
            package_sources(motif.agent, motif.viewer), ensure_ascii=False
        ),
        "manifest.json": json.dumps(example_manifest(name, version), ensure_ascii=False),
    }
    for shared in SHARED_FILES:
        files[shared] = (BROWSER / shared).read_text(encoding="utf-8")
    for data in sorted(folder.glob("*.json")):
        files[data.name] = data.read_text(encoding="utf-8")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the files a browser example page serves, except Pyodide."
    )
    parser.add_argument("names", nargs="*", default=sorted(APP_MODULES))
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "dist" / "browser")
    arguments = parser.parse_args()
    for name in arguments.names:
        target = arguments.output / name
        target.mkdir(parents=True, exist_ok=True)
        for file_name, text in built_files(name).items():
            (target / file_name).write_text(text, encoding="utf-8")
        print(f"built {name} into {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
