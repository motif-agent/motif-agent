"""Check the boundary between the standard blocks and packs.

The standard blocks (``motif.agent``) hold mechanisms, contracts and the formats of standards.
Packs (``motif.packs``) hold what belongs to one language, country, domain, format, protocol or
service: words, code lists, allocation tables, legal rules. So:

1. ``motif.agent`` never imports ``motif.packs``.
2. A pack imports only public ``motif.agent`` paths (no part starting with ``_``) and no other
   pack; a contract that several packs share moves into ``motif.agent.contracts``.
3. ``motif.agent`` code holds no Hangul, Han or kana in its strings (docstrings and comments
   aside), and no country calling code such as ``+82``. Full-width and CJK punctuation are
   Unicode and allowed.

``ALLOWED`` lists the exceptions. A Unicode range is not language data and stays. What was in
the standard blocks before packs names the pack that is its public home, and stays until the
release named there.
"""

import ast
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "motif"
CORE = SOURCE / "agent"
PACKS = SOURCE / "packs"
# Hangul syllables and jamo, Han ideographs, hiragana and katakana.
SCRIPT = re.compile("[ᄀ-ᇿ㄰-㆏가-힣㐀-䶿一-鿿぀-ヿ]")
# A country calling code written into a pattern or a string: +82, \+82.
CALLING_CODE = re.compile(r"(?<![\w+])\\?\+[1-9][0-9]{0,2}(?![0-9])")


@dataclass(frozen=True)
class Allowed:
    reason: str
    home: str | None = None
    until: str | None = None


ALLOWED = {
    "agent/blocks/normalize/service.py": Allowed(
        "the Unicode range of compatibility jamo, which NFKC would fold"
    ),
    "agent/blocks/resolve_date/service.py": Allowed(
        "Korean date rules, the default before packs", "motif.packs.ko.date", "1.0"
    ),
    "agent/blocks/mask_pii/service.py": Allowed(
        "Korean phone and resident numbers, the default before packs",
        "motif.packs.kr.patterns",
        "1.0",
    ),
}


def relative(path: Path) -> str:
    return path.relative_to(SOURCE).as_posix()


def modules(tree: Path) -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(tree.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported(module: ast.Module) -> Iterator[tuple[int, str]]:
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}"


def import_problems(path: Path, module: ast.Module, pack: str | None) -> Iterator[str]:
    where = relative(path)
    for line, name in imported(module):
        parts = name.split(".")
        if pack is None and parts[:2] == ["motif", "packs"]:
            yield f"{where}:{line}: the standard blocks import the pack module {name}"
        if pack is None:
            continue
        if parts[:2] == ["motif", "agent"] and any(part.startswith("_") for part in parts):
            yield f"{where}:{line}: pack {pack} imports the internal path {name}"
        if parts[:2] == ["motif", "packs"] and len(parts) > 2 and parts[2] != pack:
            yield f"{where}:{line}: pack {pack} imports another pack, {name}"


def docstrings(module: ast.Module) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(module):
        if (
            isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
        ):
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def literal_problems(path: Path, module: ast.Module) -> Iterator[str]:
    skipped = docstrings(module)
    found: dict[int, str] = {}
    for node in ast.walk(module):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in skipped or node.lineno in found:
            continue
        if SCRIPT.search(node.value):
            found[node.lineno] = "a string holds Hangul, Han or kana"
        elif CALLING_CODE.search(node.value):
            found[node.lineno] = "a string holds a country calling code"
    for line, problem in sorted(found.items()):
        yield f"{relative(path)}:{line}: {problem}"


def problems() -> list[str]:
    found: list[str] = []
    listed: set[str] = set()
    for path, module in modules(CORE):
        found += import_problems(path, module, None)
        literals = list(literal_problems(path, module))
        if relative(path) in ALLOWED:
            listed.add(relative(path))
            if not literals:
                found.append(f"{relative(path)}: is allowed but has nothing left to allow")
            continue
        found += literals
    found += [f"{where}: is allowed but does not exist" for where in sorted(set(ALLOWED) - listed)]
    if PACKS.is_dir():
        for path, module in modules(PACKS):
            pack = path.relative_to(PACKS).parts[0]
            found += import_problems(path, module, pack)
    return found


def main() -> int:
    failures = problems()
    if not failures:
        print("ok  the standard blocks import no pack and hold no language or country data")
        for where, allowed in ALLOWED.items():
            moving = f"; moves to {allowed.home} by {allowed.until}" if allowed.home else ""
            print(f"    allowed: {where}: {allowed.reason}{moving}")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
