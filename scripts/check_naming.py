"""Check public names: import paths, standard block names and installed packs.

Public import paths have no underscores; a block is ``<subject>.<verb>`` or ``<verb>``; a pack
block is ``<pack>.<subject>.<verb>``. Internal names (a leading underscore) follow PEP 8 only.
"""

import argparse
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from motif.agent.app.pack import find_packs, load_pack
from motif.agent.blocks.names import PUBLIC_NAMES
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.naming import PART, VERBS, split_name

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "motif"
# Trees whose module paths are public. Packs live in the motif.packs namespace.
PUBLIC_TREES = ("agent/blocks", "agent/contracts", "packs")
# Blocks published before this rule, kept importable under their old paths.
LEGACY_PATHS = frozenset(role for role in PUBLIC_NAMES if "_" in role)
# Standard blocks whose public name is a noun, kept for compatibility.
NOUN_BLOCKS = frozenset({"guardrail"})
ABBREVIATIONS = {
    "amt": "amount",
    "calc": "calculate",
    "cfg": "configuration",
    "doc": "document",
    "eval": "evaluation",
    "expr": "expression",
    "fin": "finance",
    "norm": "normalize",
}
TIERS = frozenset({"advanced", "basic", "enterprise", "premium", "pro"})
STANDARD_NUMBER = re.compile(r"^(base|crc|iso|md|sha|utf)\d+$")


def part_problems(part: str) -> Iterator[str]:
    if not PART.fullmatch(part):
        yield f"{part!r} is not lowercase letters and digits without underscores"
        return
    if part in ABBREVIATIONS:
        yield f"{part!r} is an abbreviation; write {ABBREVIATIONS[part]!r}"
    if part in TIERS:
        yield f"{part!r} names a tier, not a capability"
    if any(character.isdigit() for character in part) and not STANDARD_NUMBER.fullmatch(part):
        yield f"{part!r} has digits but is not a standard name such as iso20022"


def module_parts(tree: Path) -> Iterator[tuple[str, str]]:
    for path in sorted(tree.rglob("*.py")):
        relative = path.relative_to(SOURCE).with_suffix("")
        parts = [part for part in relative.parts if part != "__init__"]
        for index, part in enumerate(parts):
            if part.startswith("_"):
                break
            yield ".".join(parts[: index + 1]), part


def path_problems(trees: Iterable[str] = PUBLIC_TREES) -> list[str]:
    problems: dict[str, str] = {}
    for tree in trees:
        directory = SOURCE / tree
        if not directory.is_dir():
            continue
        for dotted, part in module_parts(directory):
            if part in LEGACY_PATHS or dotted in problems:
                continue
            for problem in part_problems(part):
                problems[dotted] = f"motif.{dotted}: {problem}"
    return sorted(problems.values())


def name_problems(name: str, *, nouns: frozenset[str] = frozenset()) -> list[str]:
    try:
        parts = split_name(name)
    except SdkError as error:
        return [f"{name}: {error}"]
    found = [f"{name}: {problem}" for part in parts for problem in part_problems(part)]
    if parts[-1] not in VERBS and name not in nouns:
        found.append(f"{name}: {parts[-1]!r} is not an approved verb")
    return found


def block_problems() -> list[str]:
    return [
        problem
        for name in sorted(PUBLIC_NAMES.values())
        for problem in name_problems(name, nouns=NOUN_BLOCKS)
    ]


def pack_problems() -> tuple[int, list[str]]:
    found = find_packs()
    problems: list[str] = []
    for pack in found:
        problems += [f"pack {pack.name}: {problem}" for problem in part_problems(pack.name)]
        try:
            load_pack(pack)
        except Exception as error:
            problems.append(f"pack {pack.name}: {error}")
    return len(found), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="check public names")
    parser.add_argument(
        "--no-packs", action="store_true", help="skip packs installed through entry points"
    )
    options = parser.parse_args(argv)
    failures = path_problems()
    if not failures:
        print("ok  public import paths have no underscores, abbreviations or tiers")
    blocks = block_problems()
    failures += blocks
    if not blocks:
        print(f"ok  {len(PUBLIC_NAMES)} standard blocks are named <subject>.<verb> or <verb>")
    if not options.no_packs:
        count, packs = pack_problems()
        failures += packs
        if not packs:
            print(f"ok  {count} installed packs load under the names their entry points give")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
