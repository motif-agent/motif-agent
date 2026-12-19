"""Scaffold packs/<group>/<name>/ and register it in tystio-packs and the core's extras."""

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import NoReturn

from tystio.agent.app.pack import Pack
from tystio.agent.sdk.errors import SdkError
from workspace import GLOSSARY_GROUPS, ROOT, PackProject, link_shared, pack_projects

MODULE = "scripts/new_pack.py"
LINK = "[tystio-agent](https://github.com/motif-agent/motif-agent)"
CONTROL = re.compile(r"[\x00-\x1f\x7f]")

PYPROJECT = """# Settings for the repository tools only: the pack ships in tystio-packs.

[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
addopts = "--strict-markers"
"""

README = """# tystio.packs.{name}

{title} {group} pack for {link}{summary}.

```bash
pip install "tystio-agent[{name}]"
```

```python
from tystio.packs import {name}
```

The pack ships in `tystio-packs`; the `{name}` extra installs it and its third-party packages.
"""

INIT = '''"""The {name} pack."""

from tystio.agent.app.pack import Pack

pack = Pack("{name}", group="{group}"{codes}, license="Apache-2.0")

__all__ = ["pack"]
'''

SHARED = """pythonpath = ["tests/shared"]

[tool.tystio]
shared = true
"""

GLOSSARY = '''"""The source terms behind the {name} pack's names, and the words its names avoid."""

from types import MappingProxyType

TERMS: MappingProxyType[str, str] = MappingProxyType({{}})
AVOID: MappingProxyType[str, str] = MappingProxyType({{}})

__all__ = ["AVOID", "TERMS"]
'''

GLOSSARY_TEST = """from tystio.packs.{name} import glossary


def test_every_avoided_word_points_to_a_glossary_name() -> None:
    assert set(glossary.AVOID.values()) <= set(glossary.TERMS.values())
"""

TEST = """from tystio.packs import {name}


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


def one_line(field: str, value: str) -> str:
    """The value for the README's first line; control characters are refused."""
    if CONTROL.search(value):
        refuse(field, "must be one line of text without control characters")
    return value


def insert_before(text: str, found: int, line: str) -> str:
    return f"{text[:found]}{line}\n{text[found:]}"


def section(text: str, header: str) -> int:
    found = text.find(f"\n{header}\n")
    if found < 0:
        refuse("pyproject", f"cannot find {header} in pyproject.toml")
    return found + len(header) + 2


def append_to_table(text: str, header: str, line: str) -> str:
    """The text with ``line`` as the last entry of the table under ``header``."""
    start = section(text, header)
    end = text.find("\n\n", start)
    return insert_before(text, len(text) if end < 0 else end + 1, line)


def append_to_array(text: str, header: str, key: str, item: str) -> str:
    """The text with ``item`` as the last element of the multi-line array ``key``."""
    start = text.find(f"\n{key} = [\n", section(text, header) - 1)
    if start < 0:
        refuse("pyproject", f"cannot find {key} under {header} in pyproject.toml")
    return insert_before(text, text.index("\n]", start) + 1, f'    "{item}",')


def with_extra(text: str, name: str, requirements: str) -> str:
    """The text with the extra ``name`` just before the ``all`` extra."""
    if re.search(rf"^{name} = ", text, re.MULTILINE):
        refuse("name", f"pyproject.toml already has an extra or entry point named {name!r}")
    extras = section(text, "[project.optional-dependencies]")
    found = re.compile(r"^all = \[", re.MULTILINE).search(text, extras)
    if found is None:
        refuse("pyproject", "cannot find the all extra in pyproject.toml")
    return insert_before(text, found.start(), f"{name} = {requirements}")


def registered(text: str, name: str, group: str, version: str) -> str:
    """The root pyproject with the pack's extra on tystio-packs and its mypy path."""
    text = with_extra(text, name, f'["tystio-packs[{name}]=={version}"]')
    return append_to_array(text, "[tool.mypy]", "mypy_path", f"packs/{group}/{name}/src")


def registered_in_packs(text: str, name: str, group: str) -> str:
    """packs/pyproject.toml with the pack's extra, entry point, wheel and sdist paths."""
    text = with_extra(text, name, "[]")
    entry = f'{name} = "tystio.packs.{name}:pack"'
    text = append_to_table(text, '[project.entry-points."tystio.packs"]', entry)
    folder = f"{group}/{name}"
    wheel = "[tool.hatch.build.targets.wheel]"
    text = append_to_array(text, wheel, "packages", f"{folder}/src/tystio")
    text = append_to_array(text, wheel, "dev-mode-dirs", f"{folder}/src")
    return append_to_array(text, "[tool.hatch.build.targets.sdist]", "only-include", folder)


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
    """Write the pack project and register it in both pyprojects; returns its folder."""
    spoken, locales = codes(name, group, languages or [])
    ending = f": {summary}" if summary else ""
    described = one_line("title", title or name), one_line("summary", ending)
    try:
        Pack(name, group=group, languages=spoken, locales=locales)
    except SdkError as error:
        refuse("pack", str(error))
    if any(project.name == name for project in pack_projects(root)):
        refuse("name", f"the pack {name!r} already exists")
    path = root / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    version = tomllib.loads(text)["project"]["version"]
    updated = registered(text, name, group, version)
    packs_path = root / "packs" / "pyproject.toml"
    packs_updated = registered_in_packs(packs_path.read_text(encoding="utf-8"), name, group)
    project = root / "packs" / group / name
    source = project / "src" / "tystio" / "packs" / name
    source.mkdir(parents=True)
    (project / "tests").mkdir()
    fields = {
        "name": name,
        "group": group,
        "title": described[0],
        "summary": described[1],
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
    (source / "__init__.py").write_text(INIT.format(**fields), encoding="utf-8")
    (source / "py.typed").write_text("", encoding="utf-8")
    (project / "tests" / f"test_{name}_tools.py").write_text(TEST.format(**fields), "utf-8")
    if group in GLOSSARY_GROUPS:
        (source / "glossary.py").write_text(GLOSSARY.format(**fields), encoding="utf-8")
        test = project / "tests" / f"test_{name}_glossary.py"
        test.write_text(GLOSSARY_TEST.format(**fields), encoding="utf-8")
    if shared:
        link_shared(PackProject(project), root)
    path.write_text(updated, encoding="utf-8")
    packs_path.write_text(packs_updated, encoding="utf-8")
    return project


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
    print(f"ok  added the {options.name} extras, entry point, wheel, sdist and mypy paths")
    if options.shared:
        print("ok  linked packs/_shared; uv run python scripts/check_shared.py checks the links")
    if not options.no_lock:
        subprocess.run(["uv", "lock"], cwd=options.root, check=True)
        subprocess.run(["uv", "sync"], cwd=options.root, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
