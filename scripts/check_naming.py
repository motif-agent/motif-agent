"""Check public names: import paths, standard block names and installed packs."""

import argparse
import ast
import hashlib
import importlib
import inspect
import pkgutil
import re
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import Any

from tystio.agent.app.pack import Pack, find_packs, load_pack
from tystio.agent.blocks.catalog import standard_names
from tystio.agent.sdk.agents.nodes import node_spec_of
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.naming import PART, VERBS, split_name
from tystio.agent.sdk.profile import Profile, Setting
from workspace import (
    GLOSSARY_GROUPS,
    ROOT,
    PackProject,
    Rule,
    pack_projects,
    pack_sources,
    rule_table,
    tystio_roots,
)

SOURCE = ROOT / "src" / "tystio"
PUBLIC_TREES = ("agent/blocks", "agent/contracts", "packs")
NOUN_BLOCKS: Mapping[str, str] = MappingProxyType(
    {"guardrail": "released in 0.1 as a noun; renaming it would break every app that calls it"}
)
ABBREVIATIONS = {
    "amt": "amount",
    "cnt": "count",
    "idx": "index",
    "msg": "message",
    "num": "number",
    "tmp": "temporary",
    "val": "value",
    "calc": "calculate",
    "cfg": "configuration",
    "doc": "document",
    "eval": "evaluation",
    "expr": "expression",
    "fin": "finance",
    "norm": "normalize",
}
RESERVED_DIGESTS = frozenset(
    {
        "07ed400759a0f606a8b5bfa84712aabe7d1b1c45cb6536c8a5727446b6647b84",
        "268ad70eb5bc4737a2ae28162cbca30118cc94520e49ef1ac5f72c85d3f2caa9",
        "870dc23d21836b97b58a7753922edc8512764e83c02586f3d8f14c11f760550b",
        "9b97ac5e767e5393cd0eed09a8e51b6f3775eba38f792593ea016e8ba9e996b0",
        "ad95d5fa651ba86d8923fe1238d24a4f1988a752acfe426ac72ac7c04471bc17",
        "c5df50f999eb649abc0cd48c40907fe29c5ba71e4534a5cc63ae6e3d26234f1d",
        "d21f85ea38166303ce58e06134b5cc4a5c900c409ab2a500ff7c9225109a09bb",
        "fbb7b5bf4ca348eeeebf8cc3660712859a5a1fbf18e83217a57ce203fb51d5c2",
    }
)
STANDARD_NUMBER = re.compile(r"^(base|crc|iso|md|sha|utf)\d+$")
PACKS_PACKAGE = "tystio.packs"
MAX_WORDS = 3
CODE = re.compile(r"^[a-z]{2}$")
WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[0-9]+")
GLOSSARY = "glossary.py"
LOCALE_VERBS = frozenset(
    {"detect", "extract", "format", "mask", "match", "normalize", "parse", "resolve", "validate"}
)
BLOCKS_PACKAGE = "tystio.agent.blocks"
CONTRACTS_PACKAGE = "tystio.agent.contracts"
SDK_MODULES = ("tystio.agent.sdk.naming", "tystio.agent.sdk.profile")


@dataclass(frozen=True)
class Exempt:
    names: frozenset[str]
    reason: str


EXEMPT_FUNCTIONS: Mapping[str, Exempt] = MappingProxyType({})


def is_reserved(part: str) -> bool:
    return hashlib.sha256(part.encode()).hexdigest() in RESERVED_DIGESTS


def part_problems(part: str) -> Iterator[str]:
    if not PART.fullmatch(part):
        yield f"{part!r} is not lowercase letters and digits without underscores"
        return
    if part in ABBREVIATIONS:
        yield f"{part!r} is an abbreviation; write {ABBREVIATIONS[part]!r}"
    if is_reserved(part):
        yield f"{part!r} is a reserved word; name what it does"
    if any(character.isdigit() for character in part) and not STANDARD_NUMBER.fullmatch(part):
        yield f"{part!r} has digits but is not a standard name such as iso20022"


def module_parts(tree: Path, tystio: Path) -> Iterator[tuple[str, str]]:
    for path in sorted(tree.rglob("*.py")):
        relative = path.relative_to(tystio).with_suffix("")
        parts = [part for part in relative.parts if part != "__init__"]
        for index, part in enumerate(parts):
            if part.startswith("_"):
                break
            yield ".".join(parts[: index + 1]), part


def path_problems(trees: Iterable[str] = PUBLIC_TREES) -> list[str]:
    problems: dict[str, str] = {}
    for tystio in tystio_roots(ROOT, SOURCE):
        for tree in trees:
            directory = tystio / tree
            if not directory.is_dir():
                continue
            for dotted, part in module_parts(directory, tystio):
                if dotted in problems:
                    continue
                for problem in part_problems(part):
                    problems[dotted] = f"tystio.{dotted}: {problem}"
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


def setting_problems(name: str) -> list[str]:
    try:
        parts = split_name(name)
    except SdkError as error:
        return [f"setting {name}: {error}"]
    return [f"setting {name}: {problem}" for part in parts for problem in part_problems(part)]


def block_problems() -> list[str]:
    return [
        problem
        for name in sorted(standard_names())
        for problem in name_problems(name, nouns=frozenset(NOUN_BLOCKS))
    ]


def declared_problems(pack: Pack) -> list[str]:
    found: list[str] = []
    for declaration in pack.declarations.tools:
        _, resource, action = declaration.registered.route
        name = f"{resource}.{action}"
        found += [f"tool {problem}" for problem in name_problems(name)]
    for block in pack.declarations.blocks:
        spec = node_spec_of(block)
        if spec is not None and spec.role is not None:
            found += [f"block {problem}" for problem in name_problems(spec.role)]
    return found


def placement_problems(pack: Pack, project: PackProject | None) -> list[str]:
    if project is None:
        return []
    if project.group != pack.group:
        return [f"lives in packs/{project.group}/ but its group is {pack.group!r}"]
    return []


def group_problems(pack: Pack) -> list[str]:
    found: list[str] = []
    if pack.group == "language" and not (CODE.fullmatch(pack.name) and pack.name in pack.languages):
        found.append("a language pack is named by its ISO 639-1 code and lists it in languages")
    if pack.group != "locale":
        return found
    if not (CODE.fullmatch(pack.name) and pack.name.upper() in pack.locales):
        found.append("a locale pack is named by its ISO 3166-1 code and lists it in locales")
    routes = [declaration.registered.route for declaration in pack.declarations.tools]
    for _, resource, action in routes:
        if action not in LOCALE_VERBS:
            found.append(
                f"tool {resource}.{action}: a locale pack identifies and writes things; "
                f"{action!r} decides, so it belongs in a domain pack"
            )
    return found


def identifier_words(name: str) -> list[str]:
    bare = name.strip("_")
    if "_" in bare or bare.islower() or bare.isupper():
        return [word.lower() for word in bare.split("_") if word]
    return [word.lower() for word in WORD.findall(bare)]


def identifiers(tree: ast.AST) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            yield node.lineno, node.name
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.lineno, node.id
        elif isinstance(node, ast.arg):
            yield node.lineno, node.arg
        elif isinstance(node, ast.TypeAlias):
            yield node.lineno, node.name.id


def glossary_table(path: Path, table: str) -> dict[str, str]:
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign):
            names, value = [getattr(t, "id", None) for t in node.targets], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            names, value = [getattr(node.target, "id", None)], node.value
        else:
            continue
        if names == [table]:
            value = value.args[0] if isinstance(value, ast.Call) else value
            found = ast.literal_eval(value)
            if isinstance(found, dict):
                return {str(key): str(name) for key, name in found.items()}
    return {}


def identifier_problems(path: Path, avoided: Mapping[str, str]) -> Iterator[str]:
    seen: set[str] = set()
    for line, name in identifiers(ast.parse(path.read_text(encoding="utf-8"))):
        words = identifier_words(name)
        if name in seen or name.startswith("__"):
            continue
        seen.add(name)
        where = f"{path.relative_to(ROOT).as_posix()}:{line}: {name}"
        if len(words) > MAX_WORDS:
            yield f"{where}: {len(words)} words; the pack, module and verb carry the rest"
        for word in words:
            if word in ABBREVIATIONS:
                yield f"{where}: {word!r} is an abbreviation; write {ABBREVIATIONS[word]!r}"
            if word in avoided:
                yield f"{where}: the glossary names this {avoided[word]!r}, not {word!r}"


def source_problems() -> list[str]:
    found: list[str] = []
    for project in pack_projects(ROOT):
        glossary = project.source / GLOSSARY
        avoided: dict[str, str] = {}
        if project.group in GLOSSARY_GROUPS:
            if not glossary.is_file():
                found.append(
                    f"pack {project.name}: a {project.group} pack keeps its terms in {GLOSSARY}"
                )
            else:
                avoided = glossary_table(glossary, "AVOID")
        for path in sorted(project.source.rglob("*.py")):
            if path != glossary:
                found += identifier_problems(path, avoided)
    return found


def pack_problems() -> tuple[int, list[str]]:
    found = find_packs()
    projects = {project.name: project for project in pack_projects(ROOT)}
    problems = [
        f"pack {name}: packs/{project.group}/{name} is not installed; run uv sync"
        for name, project in sorted(projects.items())
        if name not in {pack.name for pack in found}
    ]
    for pack in found:
        problems += [f"pack {pack.name}: {problem}" for problem in part_problems(pack.name)]
        try:
            loaded = load_pack(pack)
        except Exception as error:  # noqa: BLE001
            problems.append(f"pack {pack.name}: {error}")
            continue
        problems += [f"pack {pack.name}: {problem}" for problem in declared_problems(loaded)]
        placed = placement_problems(loaded, projects.get(pack.name))
        problems += [f"pack {pack.name}: {problem}" for problem in placed]
        problems += [f"pack {pack.name}: {problem}" for problem in group_problems(loaded)]
    return len(found), problems


def pack_modules() -> tuple[str, ...]:
    found: list[str] = []
    for _, directory in pack_sources(ROOT):
        for path in sorted(directory.rglob("*.py")):
            relative = path.relative_to(directory.parent).with_suffix("")
            parts = [part for part in relative.parts if part != "__init__"]
            if parts and not any(part.startswith("_") for part in parts):
                found.append(".".join([PACKS_PACKAGE, *parts]))
    return tuple(found)


def block_modules() -> tuple[str, ...]:
    subjects = {name.split(".")[0] for name in standard_names()}
    return tuple(f"{BLOCKS_PACKAGE}.{subject}" for subject in sorted(subjects))


def contract_modules() -> tuple[str, ...]:
    package = importlib.import_module(CONTRACTS_PACKAGE)
    found = [CONTRACTS_PACKAGE]
    for module in pkgutil.walk_packages(package.__path__, f"{CONTRACTS_PACKAGE}."):
        if not any(part.startswith("_") for part in module.name.split(".")):
            found.append(module.name)
    return tuple(sorted(found))


def exported(module: ModuleType) -> Iterator[tuple[str, Any]]:
    for name in getattr(module, "__all__", ()):
        yield name, getattr(module, name)


def function_problems(
    module: ModuleType,
    exempt: frozenset[str] = frozenset(),
    *,
    nouns: frozenset[str] = frozenset(),
) -> list[str]:
    return [
        f"{module.__name__}.{name}: an exported function is named by one approved verb"
        for name, value in exported(module)
        if inspect.isfunction(value) and name not in VERBS | exempt | nouns
    ]


def profile_problems(module: ModuleType) -> list[str]:
    found: list[str] = []
    for name, value in vars(module).items():
        if isinstance(value, Profile):
            names: Iterable[str] = sorted(value.settings)
        elif isinstance(value, Setting):
            names = [value.name]
        else:
            continue
        found += [
            f"{module.__name__}.{name}: {problem}" for n in names for problem in setting_problems(n)
        ]
    return found


def export_problems(modules: Iterable[str] | None = None) -> list[str]:
    targets = (
        (*pack_modules(), *block_modules(), *contract_modules(), *SDK_MODULES)
        if modules is None
        else tuple(modules)
    )
    found: list[str] = []
    used: set[str] = set()
    for target in targets:
        module = importlib.import_module(target)
        exempt = EXEMPT_FUNCTIONS.get(target)
        names = frozenset() if exempt is None else exempt.names
        if exempt is not None:
            held = {name for name, value in exported(module) if inspect.isfunction(value)}
            used.add(target)
            found += [
                f"{target}.{name}: is exempt but is not an exported function"
                for name in sorted(names - held)
            ]
        nouns = frozenset(NOUN_BLOCKS) if target.startswith(f"{BLOCKS_PACKAGE}.") else frozenset()
        found += function_problems(module, names, nouns=nouns)
        found += profile_problems(module)
    if modules is None:
        found += [
            f"{target}: is exempt but not checked"
            for target in EXEMPT_FUNCTIONS
            if target not in used
        ]
    return sorted(dict.fromkeys(found))


RULES = (
    Rule(
        "NAM101",
        "공개 import 경로: `agent/blocks`, `agent/contracts`, 각 팩 아래의 모듈 경로(`_`로 "
        "시작하는 부분부터 아래는 제외)",
        "경로의 이름 부분이 아래 이름 부분 규칙을 어김",
    ),
    Rule(
        "NAM102",
        "표준 블록 이름(`blocks.catalog`의 모든 이름)",
        "이름 부분 규칙을 어기거나, 마지막 부분이 `VERBS`의 동사가 아님(`NOUN_BLOCKS`의 "
        "`guardrail` 제외)",
    ),
    Rule(
        "NAM103",
        "내보낸 함수: 팩의 공개 모듈, 표준 블록 모듈, `contracts`, `sdk.naming`, "
        "`sdk.profile`의 `__all__`",
        "함수 이름이 `VERBS`의 동사 한 단어가 아님(`EXEMPT_FUNCTIONS` 제외)",
    ),
    Rule(
        "NAM104",
        "`EXEMPT_FUNCTIONS`",
        "예외로 적은 이름이 내보낸 함수가 아니거나, 예외로 적은 모듈을 검사하지 않음",
    ),
    Rule(
        "NAM105",
        "NAM103 모듈의 `Profile`·`Setting` 설정 이름",
        "이름 부분 규칙을 어김(동사는 요구하지 않음)",
    ),
    Rule(
        "NAM106",
        "설치된 팩(`--no-packs`면 건너뜀)",
        "`packs/` 아래 팩이 entry point로 설치되어 있지 않음",
    ),
    Rule(
        "NAM107",
        "설치된 팩",
        "팩 이름이 이름 부분 규칙을 어기거나, 도구 이름이나 블록 role이 동사로 끝나지 않음",
    ),
    Rule(
        "NAM108",
        "설치된 팩",
        "팩 폴더의 그룹이 `Pack.group`과 다름",
    ),
    Rule(
        "NAM109",
        "설치된 `language`·`locale` 팩",
        "`language` 팩의 두 글자 이름이 `languages`에 없거나, `locale` 팩의 두 글자 이름의 "
        "대문자가 `locales`에 없거나, `locale` 팩 도구가 `LOCALE_VERBS` 밖의 동사를 씀",
    ),
    Rule(
        "NAM110",
        "팩 식별자: `glossary.py`를 뺀 팩 소스의 함수·클래스·타입 별칭 이름, 대입한 이름, "
        "모든 인자",
        "단어가 3개를 넘거나(snake_case는 `_`, CamelCase는 대문자로 나눔), 약어나 "
        "`glossary.py`의 `AVOID` 낱말을 씀",
    ),
    Rule(
        "NAM111",
        "`locale`·`domain`·`governance` 팩",
        "`glossary.py`가 없음",
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="check public names")
    parser.add_argument(
        "--no-packs", action="store_true", help="skip packs installed through entry points"
    )
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the rule table of CONTRIBUTING.ko.md section 14 and exit",
    )
    options = parser.parse_args(argv)
    if options.table:
        print(rule_table(RULES))
        return 0
    failures = path_problems()
    if not failures:
        print("ok  public import paths have no underscores, abbreviations or reserved words")
    blocks = block_problems()
    failures += blocks
    if not blocks:
        print(f"ok  {len(standard_names())} standard blocks are named <subject>.<verb> or <verb>")
        for noun, reason in NOUN_BLOCKS.items():
            print(f"    noun: {noun}: {reason}")
    exports = export_problems()
    failures += exports
    if not exports:
        print("ok  exported functions are approved verbs; profile settings are well named")
        for target, exempt in EXEMPT_FUNCTIONS.items():
            print(f"    exempt: {target}: {', '.join(sorted(exempt.names))}: {exempt.reason}")
    if not options.no_packs:
        count, packs = pack_problems()
        failures += packs
        if not packs:
            print(f"ok  {count} installed packs are well named and sit in their group's folder")
    sources = source_problems()
    failures += sources
    if not sources:
        print("ok  pack identifiers are short, spelled out and follow each pack's glossary")
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
