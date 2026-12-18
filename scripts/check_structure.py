"""Check the structure rules that keep fixed defects from coming back."""

import argparse
import ast
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from workspace import ROOT, Rule, pack_code, rule_table

CORE = ROOT / "src" / "motif" / "agent"
TESTS = (ROOT / "tests", *sorted((ROOT / "packs").glob("*/*/tests")))
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
SLEEPS = frozenset({"time.sleep", "asyncio.sleep"})
YIELD_ONLY = frozenset({0})

FRIENDS: dict[str, dict[str, str]] = {
    "sdk/execution/context.py": {
        "sdk/execution/frame.py": "frame_of and derived hand a context's frame to the code it runs",
    },
    "sdk/execution/runtime.py": {
        "sdk/execution/context.py": "a new context takes the services of the runtime it runs in",
    },
}

MODULE_STATE: dict[str, str] = {
    "_internal/runtime/effects/registry.py:_IN_FLIGHT": (
        "every runtime that writes to one journal object shares its in-flight effect counts"
    ),
    "platform/forking.py:_TRACKED": ("fork hooks are process-wide; they find live objects here"),
    "platform/forking.py:_FORKING": ("holds the objects quiesced between before- and after-fork"),
    "platform/offload.py:_THREADS": ("one serial worker thread per owner object in the process"),
    "_internal/runtime/runs/run_identity.py:_SEQUENCES": (
        "a forked child renews every live run sequence"
    ),
    "ext/forked_connections.py:_PARKED": "a forked child keeps inherited connections, unclosed",
    "ext/integrations/otel/_scope.py:_LIVE_POLICIES": (
        "the OpenTelemetry processor is process-wide; it reads the live body policies here"
    ),
    "sdk/profile.py:_REGISTERED": "a setting name means one setting in the process",
}

SHARED_FUNCTION_NAMES: dict[str, str] = {
    "classify": "the classify and batch blocks are each called through their own package",
    "generate": "the generate, output and sql blocks are each called through their own package",
    "normalize": "the normalize block and contracts.number.normalize live in separate packages",
}

REAL_TIME_TESTS: dict[str, str] = {
    "tests/bridge/test_bridge_ownership.py": "a slow upstream for the ownership timeout",
    "tests/bridge/test_bridge_proxy.py": "a slow upstream for the proxy deadline",
    "tests/core/test_core_dispatch_deadline.py": "a slow journal write past the deadline",
    "tests/core/test_core_offload.py": "work on a real serial thread across a deadline",
    "tests/ext/test_ext_audit_async.py": "the audit writer thread's batching and timeouts",
    "tests/ext/test_ext_audit_group_commit.py": "group commit across real writer threads",
    "tests/ext/test_ext_effects_postgres.py": "lock waits of a real database connection",
    "tests/ext/test_ext_effects_postgres_live.py": "lock waits of a live PostgreSQL server",
    "tests/ext/test_ext_effects_postgres_more.py": "lock waits of a real database connection",
    "tests/forking_support.py": "polls a forked child; waitpid has no timeout",
    "tests/sdk/test_sdk_audit_observers.py": (
        "a slow writer thread keeps one loop's events queued while the next loop runs"
    ),
    "tests/sdk/test_sdk_backend_journal.py": (
        "measures how long the loop stalls while a blocking journal is read on a thread"
    ),
}


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    code: str
    message: str

    def __str__(self) -> str:
        return f"{self.path.relative_to(ROOT).as_posix()}:{self.line}: {self.code} {self.message}"


def core_name(path: Path) -> str:
    return path.relative_to(CORE).as_posix()


def parsed(path: Path) -> ast.Module:
    return ast.parse(path.read_text("utf-8"), str(path))


def private(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def declared_private_names(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, (*FUNCTIONS, ast.ClassDef)):
            yield node.name
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Name)
            and node.value.id in {"self", "cls"}
        ):
            yield node.attr
        if isinstance(node, ast.ClassDef):
            for statement in node.body:
                if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                    yield statement.target.id
                if isinstance(statement, ast.Assign):
                    yield from (t.id for t in statement.targets if isinstance(t, ast.Name))


def owners_of_private_names(trees: dict[str, ast.Module]) -> dict[str, set[str]]:
    owners: dict[str, set[str]] = defaultdict(set)
    for module, tree in trees.items():
        for name in declared_private_names(tree):
            if private(name):
                owners[name].add(module)
    return owners


def class_homes(trees: dict[str, ast.Module]) -> dict[str, set[str]]:
    homes: dict[str, set[str]] = defaultdict(set)
    for module, tree in trees.items():
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                homes[node.name].add(module)
    return homes


def annotated_class(annotation: ast.expr | None) -> str | None:
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        annotation = ast.parse(annotation.value, mode="eval").body
    if isinstance(annotation, ast.Name):
        return annotation.id
    if isinstance(annotation, ast.Attribute):
        return annotation.attr
    return None


def receiver_classes(tree: ast.Module) -> dict[int, str]:
    """The annotated class of each parameter that a private attribute is read from."""
    classes: dict[int, str] = {}
    for function in ast.walk(tree):
        if not isinstance(function, FUNCTIONS):
            continue
        arguments = function.args
        hints = {
            argument.arg: name
            for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)
            if (name := annotated_class(argument.annotation)) is not None
        }
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in hints
            ):
                classes[id(node)] = hints[node.value.id]
    return classes


def owners_of_read(
    node: ast.Attribute,
    owners: set[str],
    receivers: dict[int, str],
    homes: dict[str, set[str]],
) -> set[str]:
    declared_by_class = homes.get(receivers.get(id(node), ""), set()) & owners
    return declared_by_class or owners


def granted(
    module: str, owners: set[str], friends: dict[str, dict[str, str]] | None = None
) -> bool:
    allowed = FRIENDS if friends is None else friends
    return module in owners or any(module in allowed.get(owner, {}) for owner in owners)


def same_package(module: str, imported: str) -> bool:
    package = "motif.agent." + module.rpartition("/")[0].replace("/", ".")
    return imported.rpartition(".")[0] == package.rstrip(".")


def module_file(dotted: str) -> str:
    relative = dotted.removeprefix("motif.agent.").replace(".", "/")
    return f"{relative}/__init__.py" if (CORE / relative).is_dir() else f"{relative}.py"


def private_access(
    trees: dict[str, ast.Module], friends: dict[str, dict[str, str]] | None = None
) -> Iterator[Finding]:
    owners = owners_of_private_names(trees)
    homes = class_homes(trees)
    for module, tree in trees.items():
        receivers = receiver_classes(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and private(node.attr):
                if isinstance(node.value, ast.Name) and node.value.id in {"self", "cls"}:
                    continue
                found = owners_of_read(node, owners.get(node.attr, set()), receivers, homes)
                if found and not granted(module, found, friends):
                    yield Finding(
                        CORE / module,
                        node.lineno,
                        "STR101",
                        f"reads {node.attr} of {', '.join(sorted(found))}; add a public name "
                        "or a FRIENDS entry with its reason",
                    )
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("motif."):
                imported = node.module or ""
                source = module_file(imported)
                for alias in node.names:
                    if (
                        private(alias.name)
                        and not same_package(module, f"{imported}.x")
                        and not granted(module, {source}, friends)
                    ):
                        yield Finding(
                            CORE / module,
                            node.lineno,
                            "STR101",
                            f"imports {alias.name} from {imported}",
                        )


def mutable_value(value: ast.expr) -> bool:
    if isinstance(value, (ast.Dict, ast.List, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    if not isinstance(value, ast.Call):
        return False
    function = value.func
    name = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
    return name in {
        "dict",
        "list",
        "set",
        "bytearray",
        "defaultdict",
        "OrderedDict",
        "Counter",
        "deque",
        "count",
        "WeakKeyDictionary",
        "WeakValueDictionary",
        "WeakSet",
    }


def assigned(statement: ast.stmt) -> tuple[list[str], ast.expr | None]:
    if isinstance(statement, ast.Assign):
        return [t.id for t in statement.targets if isinstance(t, ast.Name)], statement.value
    if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
        return [statement.target.id], statement.value
    return [], None


def module_state(path: Path, module: str, tree: ast.Module) -> Iterator[Finding]:
    for statement in tree.body:
        names, value = assigned(statement)
        if value is None or not mutable_value(value):
            continue
        for name in names:
            if name != "__all__" and f"{module}:{name}" not in MODULE_STATE:
                yield Finding(
                    path,
                    statement.lineno,
                    "STR102",
                    f"{name} is mutable module state; pass it in, or add a MODULE_STATE reason",
                )
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            yield Finding(path, node.lineno, "STR102", f"global {', '.join(node.names)}")


def async_twin(name: str) -> str:
    if name.startswith("__") and name.endswith("__"):
        return f"__a{name[2:]}"
    if name.startswith("_"):
        return f"_a{name[1:]}"
    return f"a{name}"


def called_names(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Attribute):
            names.add(node.attr)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            names.add(node.func.id)
    return names


def only_raises(function: ast.FunctionDef) -> bool:
    return len(function.body) == 1 and isinstance(function.body[0], ast.Raise)


def bodies_match(sync: ast.FunctionDef, asynchronous: ast.AsyncFunctionDef) -> bool:
    return [ast.dump(s) for s in sync.body] == [ast.dump(s) for s in asynchronous.body]


def pair_shares_one_path(sync: ast.FunctionDef, asynchronous: ast.AsyncFunctionDef) -> bool:
    sync_calls, async_calls = called_names(sync), called_names(asynchronous)
    return (
        asynchronous.name in sync_calls
        or sync.name in async_calls
        or any(private(name) for name in sync_calls & async_calls)
        or any(async_twin(name) in async_calls for name in sync_calls)
        or only_raises(sync)
        or bodies_match(sync, asynchronous)
    )


def sync_async_pairs(path: Path, tree: ast.Module) -> Iterator[Finding]:
    for owner in ast.walk(tree):
        if not isinstance(owner, ast.ClassDef):
            continue
        methods = {m.name: m for m in owner.body if isinstance(m, FUNCTIONS)}
        for name, method in methods.items():
            twin = methods.get(async_twin(name))
            if (
                isinstance(method, ast.FunctionDef)
                and isinstance(twin, ast.AsyncFunctionDef)
                and not pair_shares_one_path(method, twin)
            ):
                yield Finding(
                    path,
                    method.lineno,
                    "STR103",
                    f"{owner.name}.{name} and {twin.name} share no code; call one from the "
                    "other or share one helper",
                )


def duplicate_classes(trees: dict[str, ast.Module]) -> Iterator[Finding]:
    places: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for module, tree in trees.items():
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                places[node.name].append((module, node.lineno))
    for name, found in sorted(places.items()):
        for module, line in found[1:]:
            yield Finding(
                CORE / module,
                line,
                "STR104",
                f"class {name} is also defined in {found[0][0]}; give each class its own name",
            )


def exported_names(tree: ast.Module) -> set[str]:
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets
            )
            and isinstance(node.value, ast.List | ast.Tuple)
        ):
            return {
                item.value
                for item in node.value.elts
                if isinstance(item, ast.Constant) and isinstance(item.value, str)
            }
    return set()


def package_of(module: str) -> str:
    parent = module.rpartition("/")[0]
    return f"{parent}/__init__.py" if parent else "__init__.py"


def exported_twice(
    trees: dict[str, ast.Module],
) -> Iterator[tuple[str, list[tuple[str, int]], list[str]]]:
    """Public top-level function names defined in two modules or more, one of which exports it."""
    places: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for module, tree in trees.items():
        for node in tree.body:
            if isinstance(node, FUNCTIONS) and not private(node.name):
                if all(module != placed for placed, _ in places[node.name]):
                    places[node.name].append((module, node.lineno))
    for name, found in sorted(places.items()):
        if len(found) < 2:
            continue
        exporters = [
            module
            for module, _ in found
            if name in exported_names(trees[module])
            or name in exported_names(trees.get(package_of(module), ast.Module([], [])))
        ]
        if exporters:
            yield name, found, exporters


def shared_function_names(trees: dict[str, ast.Module]) -> Iterator[Finding]:
    for name, found, exporters in exported_twice(trees):
        if name in SHARED_FUNCTION_NAMES:
            continue
        for module, line in found:
            if module != exporters[0]:
                yield Finding(
                    CORE / module,
                    line,
                    "STR106",
                    f"function {name} is also exported by {exporters[0]}; give it its own "
                    "name, or add a SHARED_FUNCTION_NAMES reason",
                )


def sleep_seconds(call: ast.Call) -> object:
    if call.args and isinstance(call.args[0], ast.Constant):
        return call.args[0].value
    return None


def wall_clock_waits(tree: ast.Module) -> Iterator[ast.Call]:
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and ast.unparse(node.func) in SLEEPS
            and sleep_seconds(node) not in YIELD_ONLY
        ):
            yield node


def real_time_sleeps(path: Path, tree: ast.Module) -> Iterator[Finding]:
    if path.relative_to(ROOT).as_posix() in REAL_TIME_TESTS:
        return
    for node in wall_clock_waits(tree):
        yield Finding(
            path,
            node.lineno,
            "STR105",
            f"{ast.unparse(node)} waits on the wall clock; wait for an event or inject a "
            "clock, or add a REAL_TIME_TESTS reason",
        )


def source_files() -> Iterator[tuple[Path, str | None]]:
    if CORE.is_dir():
        for path in sorted(CORE.rglob("*.py")):
            yield path, core_name(path)
    for directory in pack_code(ROOT):
        for path in sorted(directory.rglob("*.py")):
            yield path, None


def test_files() -> Iterator[Path]:
    for directory in TESTS:
        if directory.is_dir():
            yield from sorted(directory.rglob("*.py"))


WIRED_CLASSES = frozenset(
    {
        "AuditEmitter",
        "Kernel",
        "LabelAuthority",
        "LabelTracker",
        "ManagedEffect",
        "OpenRuns",
        "ReceiptAuthority",
        "ReleaseGate",
        "RuntimeParts",
        "SecurityAssembly",
    }
)
WIRING_MODULES = frozenset({"sdk/execution/assembly.py", "sdk/execution/wiring.py"})


def wiring_outside_assembly(path: Path, module: str, tree: ast.Module) -> Iterator[Finding]:
    if module in WIRING_MODULES:
        return
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in WIRED_CLASSES
        ):
            yield Finding(
                path,
                node.lineno,
                "STR107",
                f"builds {node.func.id}; a runtime's engines are built only in "
                "sdk/execution/assembly.py",
            )


ENGINE_ACCESS = frozenset({"derived", "frame_of", "services_of"})
ENGINE_PACKAGES = ("sdk/execution/", "sdk/agents/", "sdk/release/")


def engine_access_outside(path: Path, module: str, tree: ast.Module) -> Iterator[Finding]:
    if module.startswith(ENGINE_PACKAGES):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in ENGINE_ACCESS:
                    yield Finding(
                        path,
                        node.lineno,
                        "STR108",
                        f"imports {alias.name}; only the run engine "
                        f"({', '.join(ENGINE_PACKAGES)}) reads a context's frame or "
                        "a runtime's services",
                    )


def problems() -> list[str]:
    found: list[Finding] = []
    core: dict[str, ast.Module] = {}
    for path, module in source_files():
        tree = parsed(path)
        found += sync_async_pairs(path, tree)
        if module is not None:
            core[module] = tree
            found += module_state(path, module, tree)
            found += wiring_outside_assembly(path, module, tree)
            found += engine_access_outside(path, module, tree)
    found += private_access(core)
    found += duplicate_classes(core)
    found += shared_function_names(core)
    for path in test_files():
        found += real_time_sleeps(path, parsed(path))
    found.sort(key=lambda finding: (finding.path, finding.line, finding.code))
    return [str(finding) for finding in found] + unused_entries(core)


def mutable_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for statement in tree.body:
        assigned_names, value = assigned(statement)
        if value is not None and mutable_value(value):
            names.update(assigned_names)
    return names


def friend_needed(trees: dict[str, ast.Module], owner: str, friend: str) -> bool:
    without = {
        held: {reader: why for reader, why in readers.items() if (held, reader) != (owner, friend)}
        for held, readers in FRIENDS.items()
    }
    friend_path = CORE / friend
    return any(finding.path == friend_path for finding in private_access(trees, without))


def unused_entries(trees: dict[str, ast.Module]) -> list[str]:
    """Allow-list entries that nothing in the core needs any more."""
    unused = [
        f"FRIENDS: {owner}: {friend} reads nothing private of {owner}; remove the entry"
        for owner, friends in FRIENDS.items()
        for friend in friends
        if owner in trees and friend in trees and not friend_needed(trees, owner, friend)
    ]
    for entry in MODULE_STATE:
        module, _, name = entry.partition(":")
        if module in trees and name not in mutable_names(trees[module]):
            unused.append(f"MODULE_STATE: {entry} is not mutable module state; remove the entry")
    shared = {name for name, _, _ in exported_twice(trees)}
    unused += [
        f"SHARED_FUNCTION_NAMES: {name} is no longer exported by two modules; remove the entry"
        for name in SHARED_FUNCTION_NAMES
        if name not in shared
    ]
    return unused


def stale_entries() -> list[str]:
    if not CORE.is_dir():
        return []
    stale = [f"FRIENDS: {owner}" for owner in FRIENDS if not (CORE / owner).is_file()]
    stale += [
        f"FRIENDS: {owner}: {friend}"
        for owner, friends in FRIENDS.items()
        for friend in friends
        if not (CORE / friend).is_file()
    ]
    stale += [
        f"MODULE_STATE: {entry}"
        for entry in MODULE_STATE
        if not (CORE / entry.partition(":")[0]).is_file()
    ]
    stale += [
        f"REAL_TIME_TESTS: {entry}" for entry in REAL_TIME_TESTS if not (ROOT / entry).is_file()
    ]
    unused = [
        f"REAL_TIME_TESTS: {entry} no longer waits on the wall clock; remove the entry"
        for entry in REAL_TIME_TESTS
        if (ROOT / entry).is_file() and not any(wall_clock_waits(parsed(ROOT / entry)))
    ]
    return [f"{entry} names a file that does not exist" for entry in stale] + unused


RULES = (
    Rule(
        "STR101",
        "코어 `src/motif/agent`",
        "다른 모듈이 정의한 `_` 이름을 `x._name`으로 읽거나 `from ... import _name`으로 "
        "가져옴. `x`가 클래스로 주석된 매개변수면 그 클래스를 정의한 모듈을 주인으로 보고, "
        "아니면 같은 이름을 정의한 모든 모듈을 주인으로 봄. 주인 모듈이 `FRIENDS`에 이유와 "
        "함께 읽는 모듈을 적었거나, 같은 패키지의 `_` 모듈을 가져오면 통과. `self`·`cls`의 "
        "속성은 검사하지 않음. 읽는 모듈이 주인의 `_` 이름을 더 읽지 않으면 `FRIENDS`에서 "
        "빼라고 실패",
    ),
    Rule(
        "STR102",
        "코어 `src/motif/agent`",
        "모듈 최상단에서 바뀌는 값(`[]`, `{}`, `set()`, `dict()`, `defaultdict()`, "
        "`WeakSet()`, `WeakKeyDictionary()` 등)을 이름에 묶음, 또는 `global`을 씀. "
        "`__all__`과 `MODULE_STATE`에 이유와 함께 적은 이름은 통과. 목록의 이름이 더는 바뀌는 "
        "값이 아니면 목록에서 빼라고 실패",
    ),
    Rule(
        "STR103",
        "코어 `src/motif/agent`, 팩 소스",
        "한 클래스에 동기 메서드 `name`과 비동기 `aname`(`_name`/`_aname`, "
        "`__enter__`/`__aenter__`)이 함께 있는데 한쪽이 다른 쪽을 부르지 않고, 같은 `_` "
        "도우미를 함께 부르지 않고, 짝 메서드(`close`/`aclose`)를 나란히 부르지도 않음. "
        "동기 쪽이 `raise` 한 줄이거나 두 본문이 같으면 통과",
    ),
    Rule(
        "STR104",
        "코어 `src/motif/agent`",
        "`_`로 시작하지 않는 같은 이름의 클래스를 모듈 최상단에 두 곳 이상에서 정의함",
    ),
    Rule(
        "STR105",
        "`tests`, 팩 `tests`",
        "`time.sleep(...)`이나 `asyncio.sleep(...)`을 0이 아닌 값으로 부름. "
        "`REAL_TIME_TESTS`에 이유와 함께 적은 파일은 통과. 목록의 파일에 그런 대기가 더 "
        "없으면 목록에서 빼라고 실패",
    ),
    Rule(
        "STR106",
        "코어 `src/motif/agent`",
        "한 모듈이 `__all__`이나 그 패키지의 `__all__`로 내보내는 공개 함수 이름을 다른 모듈이 "
        "모듈 최상단 공개 함수로 또 정의함. 내보내지 않는 모듈 안 도우미끼리 이름이 같은 것은 "
        "검사하지 않음. `SHARED_FUNCTION_NAMES`에 이유와 함께 적은 이름은 통과. 목록의 이름이 "
        "더는 두 모듈에 있지 않으면 목록에서 빼라고 실패",
    ),
    Rule(
        "STR107",
        "코어 `src/motif/agent`",
        "실행 엔진(`WIRED_CLASSES`: `Kernel`, `ReleaseGate`, `ManagedEffect`, `AuditEmitter` 등)을 "
        "조립 모듈(`sdk/execution/assembly.py`, `sdk/execution/wiring.py`) 밖에서 만듦",
    ),
    Rule(
        "STR108",
        "코어 `src/motif/agent`",
        "실행 엔진(`sdk/execution/`, `sdk/agents/`, `sdk/release/`) 밖의 모듈이 `frame_of`, "
        "`derived`, `services_of`를 import함",
    ),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the rule table of CONTRIBUTING.ko.md section 14 and exit",
    )
    options = parser.parse_args(argv)
    if options.table:
        print(rule_table(RULES))
        return 0
    failures = [*stale_entries(), *problems()]
    if not failures:
        print(
            "ok  private names, module state, sync/async pairs, class and function names, "
            "test clocks, engines built only in assembly, frames read only by the engine"
        )
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
