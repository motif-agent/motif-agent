"""Scaffold packs/<group>/<name>/ as a new distribution and register it with the core."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import NoReturn

from motif.agent.app.pack import Pack
from motif.agent.sdk.errors import SdkError
from workspace import pack_projects

ROOT = Path(__file__).resolve().parents[1]
MODULE = "scripts/new_pack.py"
LINK = "[motif-agent](https://github.com/motif-agent/motif-agent)"
CONTROL = re.compile(r"[\x00-\x1f\x7f]")

PYPROJECT = """[project]
name = "motif-pack-{name}"
version = "{version}"
description = "{description}"
readme = "README.md"
requires-python = "{python}"
license = "Apache-2.0"
license-files = ["LICENSE"]
dependencies = ["motif-agent=={version}"]
classifiers = [
    "Development Status :: 3 - Alpha",
    "Intended Audience :: Developers",
    "Programming Language :: Python :: 3",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Programming Language :: Python :: 3.14",
    "Typing :: Typed",
]

[project.urls]
Documentation = "https://motif-agent.github.io/motif-doc/"
Repository = "https://github.com/motif-agent/motif-agent"

[project.entry-points."motif.packs"]
{name} = "motif.packs.{name}:pack"

[build-system]
requires = ["hatchling==1.33.0"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/motif"]

[tool.hatch.build.targets.sdist]
include = ["src", "tests", "README.md", "LICENSE", "pyproject.toml"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
addopts = "--strict-markers"
"""

README = """# motif-pack-{name}

{title} {group} pack for {link}{summary}.

```bash
pip install "motif-agent[{name}]"
```

```python
from motif.packs import {name}
```

The pack is released together with `motif-agent` and requires the same version.
"""

INIT = '''"""The {name} pack."""

from motif.agent.app.pack import Pack

pack = Pack("{name}", group="{group}"{codes}, license="Apache-2.0")

__all__ = ["pack"]
'''

SHARED = """
[tool.motif]
shared = true
"""

GLOSSARY_GROUPS = frozenset({"locale", "domain", "governance"})
GLOSSARY = '''"""The source terms behind the {name} pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS: MappingProxyType[str, str] = MappingProxyType({{}})
AVOID: MappingProxyType[str, str] = MappingProxyType({{}})

__all__ = ["AVOID", "TERMS"]
'''

GLOSSARY_TEST = """from motif.packs.{name} import glossary


def test_every_avoided_word_points_to_a_glossary_name() -> None:
    assert set(glossary.AVOID.values()) <= set(glossary.TERMS.values())
"""

TEST = """from motif.packs import {name}


def test_the_pack_declares_its_name_group_and_codes() -> None:
    pack = {name}.pack
    assert (pack.name, pack.group, pack.license, pack.languages, pack.locales) == (
        "{name}",
        "{group}",
        "Apache-2.0",
        {languages_tuple},
        {locales_tuple},
    )
    assert pack.declarations.tools == []
"""


def refuse(field: str, problem: str) -> NoReturn:
    raise ValueError(f"{MODULE}: {field}: {problem}")


def toml_text(field: str, value: str) -> str:
    """The value as the inside of a TOML basic string; control characters are refused."""
    if CONTROL.search(value):
        refuse(field, "must be one line of text without control characters")
    return value.replace("\\", "\\\\").replace('"', '\\"')


def insert_after_last(text: str, pattern: str, line: str, where: str) -> str:
    found = list(re.finditer(pattern, text, re.MULTILINE))
    if not found:
        refuse("pyproject", f"cannot find {where} in the root pyproject.toml")
    end = found[-1].end()
    return f"{text[:end]}\n{line}{text[end:]}"


def registered(text: str, name: str, group: str, version: str) -> str:
    """The root pyproject with the pack's extra, all entry, source, dev entry and mypy path."""
    pin = f'"motif-pack-{name}=={version}"'
    if re.search(rf"^{name} = \[", text, re.MULTILINE):
        refuse("name", f"the core already has an extra named {name!r}")
    text = insert_after_last(
        text, r"^[a-z0-9-]+ = \[\"motif-pack-[^\n]*$", f"{name} = [{pin}]", "the pack extras"
    )
    text = insert_after_last(
        text, r'^all = \[(?:\n    "motif-pack-[^\n]*",)*', f"    {pin},", "the all extra"
    )
    text = insert_after_last(
        text,
        r"^motif-(?:agent|pack-[a-z0-9]+) = \{ workspace = true \}$",
        f"motif-pack-{name} = {{ workspace = true }}",
        "the workspace sources",
    )
    text = insert_after_last(
        text, r'^    "motif-pack-[a-z0-9]+",$', f'    "motif-pack-{name}",', "the dev packs"
    )
    return insert_after_last(
        text,
        r'^    "packs/[a-z]+/[a-z0-9]+/src",$',
        f'    "packs/{group}/{name}/src",',
        "the mypy path",
    )


def codes(name: str, group: str, languages: list[str]) -> tuple[list[str], list[str]]:
    """The declared languages and locales; a locale pack also names the languages it serves."""
    if group == "language":
        return [name], []
    if group == "locale":
        if not languages:
            refuse(
                "languages", "a locale pack names the languages it serves, such as --languages ko"
            )
        return languages, [name.upper()]
    return languages, []


def scaffold(
    root: Path,
    name: str,
    group: str,
    *,
    title: str | None = None,
    summary: str | None = None,
    languages: list[str] | None = None,
    shared: bool = False,
) -> Path:
    """Write the pack project and register it in the root pyproject; returns its folder."""
    spoken, locales = codes(name, group, languages or [])
    ending = f": {summary}" if summary else ""
    described = toml_text("title", title or name), toml_text("summary", ending)
    try:
        Pack(name, group=group, languages=spoken, locales=locales)
    except SdkError as error:
        refuse("pack", str(error))
    if any(project.name == name for project in pack_projects(root)):
        refuse("name", f"the pack {name!r} already exists")
    path = root / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    core = tomllib.loads(text)["project"]
    version = str(core["version"])
    updated = registered(text, name, group, version)
    project = root / "packs" / group / name
    source = project / "src" / "motif" / "packs" / name
    source.mkdir(parents=True)
    (project / "tests").mkdir()
    fields = {
        "name": name,
        "group": group,
        "version": version,
        "python": core["requires-python"],
        "title": title or name,
        "summary": ending,
        "description": f"{described[0]} {group} pack for motif-agent{described[1]}",
        "link": LINK,
        "codes": "".join(
            f", {field}={values!r}".replace("'", '"')
            for field, values in (("locales", locales), ("languages", spoken))
            if values
        ),
        "languages_tuple": repr(tuple(spoken)).replace("'", '"'),
        "locales_tuple": repr(tuple(locales)).replace("'", '"'),
    }
    settings = PYPROJECT.format(**fields) + (SHARED if shared else "")
    (project / "pyproject.toml").write_text(settings, encoding="utf-8")
    (project / "README.md").write_text(README.format(**fields), encoding="utf-8")
    shutil.copyfile(root / "LICENSE", project / "LICENSE")
    (source / "__init__.py").write_text(INIT.format(**fields), encoding="utf-8")
    (source / "py.typed").write_text("", encoding="utf-8")
    (project / "tests" / f"test_{name}_tools.py").write_text(TEST.format(**fields), "utf-8")
    if group in GLOSSARY_GROUPS:
        (source / "glossary.py").write_text(GLOSSARY.format(**fields), encoding="utf-8")
        test = project / "tests" / f"test_{name}_glossary.py"
        test.write_text(GLOSSARY_TEST.format(**fields), encoding="utf-8")
    if shared:
        link_shared(root, source, project / "tests")
    path.write_text(updated, encoding="utf-8")
    return project


def link_shared(root: Path, source: Path, tests: Path) -> None:
    """The links ``scripts/check_shared.py --link`` makes: shared code and its tests."""
    shared = root / "packs" / "_shared"
    for link, target in (
        (source / "_shared", shared / "code"),
        (tests / "shared", shared / "tests"),
    ):
        link.symlink_to(os.path.relpath(target, link.parent), target_is_directory=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="the pack name, such as ja or iso20022")
    parser.add_argument("--group", required=True, help="language, locale, domain, format, ...")
    parser.add_argument("--title", help="the name in prose, such as Japanese or Japan")
    parser.add_argument("--summary", help="what the pack reads or checks, for the README")
    parser.add_argument(
        "--languages", default="", help="for a locale pack: comma-separated language codes"
    )
    parser.add_argument(
        "--shared", action="store_true", help="use packs/_shared: set the flag and make the links"
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--no-lock", action="store_true", help="do not run uv lock and uv sync")
    options = parser.parse_args(argv)
    try:
        project = scaffold(
            options.root,
            options.name,
            options.group,
            title=options.title,
            summary=options.summary,
            languages=[code for code in options.languages.split(",") if code],
            shared=options.shared,
        )
    except ValueError as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    print(f"ok  created {project.relative_to(options.root).as_posix()}")
    print(f"ok  added the {options.name} extra, all, workspace source, dev dependency, mypy path")
    if options.shared:
        print("ok  linked packs/_shared; uv run python scripts/check_shared.py checks the links")
    if not options.no_lock:
        subprocess.run(["uv", "lock"], cwd=options.root, check=True)
        subprocess.run(["uv", "sync"], cwd=options.root, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
