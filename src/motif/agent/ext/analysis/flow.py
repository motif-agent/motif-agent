import ast
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import motif.agent.ext.viewer  # noqa: F401 -- names the 'viewer' extra when it is missing
from motif.viewer.analysis import resolve

PARALLEL_METHOD = "parallel"
PARALLEL_ARGUMENT_REASON = "parallel arguments must be call expressions, lambdas or plain names"
SPREADABLE_NODES = (ast.List, ast.Tuple, ast.ListComp, ast.GeneratorExp)
UNFOLLOWED_BINDING_STORES = 2

Resolver = Callable[[tuple[str, ...]], object | None]


def parallel_receiver(node: ast.Call) -> str | None:
    function = node.func
    if (
        isinstance(function, ast.Attribute)
        and function.attr == PARALLEL_METHOD
        and isinstance(function.value, ast.Name)
    ):
        return function.value.id
    return None


@dataclass(frozen=True)
class _Binding:
    value: ast.expr
    visible: Mapping[str, "_Binding"]


@dataclass
class Execution:
    awaited: set[int] = field(default_factory=set)
    parallel_reasons: dict[int, str] = field(default_factory=dict)
    parallel_receivers: dict[int, str] = field(default_factory=dict)

    def runs(self, call: ast.Call, context_name: str | None) -> bool:
        """Whether the call is executed; a parallel argument counts only on the context."""
        if id(call) not in self.awaited:
            return False
        receiver = self.parallel_receivers.get(id(call))
        return receiver is None or context_name is None or receiver == context_name


class _Undetermined(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _own_expressions(node: ast.AST) -> list[ast.AST]:
    found: list[ast.AST] = []
    pending = [child for child in ast.iter_child_nodes(node) if not isinstance(child, ast.stmt)]
    while pending:
        current = pending.pop()
        found.append(current)
        pending.extend(
            child for child in ast.iter_child_nodes(current) if not isinstance(child, ast.stmt)
        )
    return found


def _blocks(node: ast.AST) -> list[list[ast.stmt]]:
    blocks: list[list[ast.stmt]] = []
    for _, value in ast.iter_fields(node):
        if not isinstance(value, list) or not value:
            continue
        if isinstance(value[0], ast.stmt):
            blocks.append(value)
        elif isinstance(value[0], ast.ExceptHandler | ast.match_case):
            for item in value:
                blocks.extend(_blocks(item))
    return blocks


def _simple_assignment(statement: ast.stmt) -> tuple[str, ast.expr] | None:
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        target, value = statement.targets[0], statement.value
    elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
        target, value = statement.target, statement.value
    else:
        return None
    return (target.id, value) if isinstance(target, ast.Name) else None


def other_bound_names(node: ast.AST) -> list[str | None]:
    if isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar):
        return [node.name]
    if isinstance(node, ast.MatchMapping):
        return [node.rest]
    if isinstance(node, ast.alias):
        return [(node.asname or node.name).split(".")[0]]
    if isinstance(node, ast.Global | ast.Nonlocal):
        return [*node.names]
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [node.name]
    return []


class _Scope:
    def __init__(self, root: ast.AST, execution: Execution) -> None:
        self._execution = execution
        self._receiver = ""
        self._stores: Counter[str] = Counter()
        self._loads: Counter[str] = Counter()
        for node in ast.walk(root):
            if isinstance(node, ast.Name):
                counter = self._loads if isinstance(node.ctx, ast.Load) else self._stores
                counter[node.id] += 1
            for name in other_bound_names(node):
                if name is not None:
                    self._stores[name] += UNFOLLOWED_BINDING_STORES

    def run(self, statements: Sequence[ast.stmt], visible: Mapping[str, _Binding]) -> None:
        known = dict(visible)
        for statement in statements:
            if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in _own_expressions(statement):
                self._use(node, known)
            for block in _blocks(statement):
                self.run(block, known)
            assignment = _simple_assignment(statement)
            if assignment is not None:
                known[assignment[0]] = _Binding(assignment[1], dict(known))

    def _lookup(self, name: str, visible: Mapping[str, _Binding]) -> _Binding | None:
        if not self._stores[name]:
            return None
        binding = visible.get(name)
        if binding is None or self._stores[name] != 1 or self._loads[name] != 1:
            raise _Undetermined(
                f"parallel argument '{name}' is not assigned exactly once before its only use, "
                "so what it runs cannot be determined"
            )
        return binding

    def _use(self, node: ast.AST, visible: Mapping[str, _Binding]) -> None:
        if isinstance(node, ast.Await) and isinstance(node.value, ast.Name):
            try:
                binding = self._lookup(node.value.id, visible)
            except _Undetermined:
                return
            if binding is not None and isinstance(binding.value, ast.Call):
                self._execution.awaited.add(id(binding.value))
        elif isinstance(node, ast.Call) and (receiver := parallel_receiver(node)) is not None:
            self._receiver = receiver
            for argument in node.args:
                try:
                    self._operand(argument, visible)
                except _Undetermined as undetermined:
                    self._execution.parallel_reasons.setdefault(id(node), undetermined.reason)

    def _spread(
        self, node: ast.expr, visible: Mapping[str, _Binding]
    ) -> tuple[list[ast.expr], Mapping[str, _Binding]]:
        if isinstance(node, ast.Name):
            binding = self._lookup(node.id, visible)
            if binding is None:
                raise _Undetermined(PARALLEL_ARGUMENT_REASON)
            if not isinstance(binding.value, SPREADABLE_NODES):
                raise _Undetermined(_unfollowed_reason(node.id))
            return self._spread(binding.value, binding.visible)
        if isinstance(node, ast.ListComp | ast.GeneratorExp):
            return [node.elt], visible
        if isinstance(node, ast.List | ast.Tuple):
            return node.elts, visible
        raise _Undetermined(PARALLEL_ARGUMENT_REASON)

    def _operand(self, node: ast.expr, visible: Mapping[str, _Binding]) -> None:
        if isinstance(node, ast.Starred):
            elements, known = self._spread(node.value, visible)
            reasons: list[str] = []
            for element in elements:
                try:
                    self._operand(element, known)
                except _Undetermined as undetermined:
                    reasons.append(undetermined.reason)
            if reasons:
                raise _Undetermined(reasons[0])
            return
        name: str | None = None
        if isinstance(node, ast.Name):
            binding = self._lookup(node.id, visible)
            if binding is None:
                return
            name, node = node.id, binding.value
        elif isinstance(node, ast.Attribute):
            return
        if isinstance(node, ast.Lambda):
            node = node.body
        if isinstance(node, ast.Call):
            self._execution.awaited.add(id(node))
            self._execution.parallel_receivers[id(node)] = self._receiver
            return
        raise _Undetermined(PARALLEL_ARGUMENT_REASON if name is None else _unfollowed_reason(name))


def _unfollowed_reason(name: str) -> str:
    return (
        f"parallel argument '{name}' holds a value that is not a call, a lambda, "
        "a list or tuple literal or a comprehension"
    )


def execution_of(tree: ast.AST) -> Execution:
    execution = Execution()
    for node in ast.walk(tree):
        if isinstance(node, ast.Await) and isinstance(node.value, ast.Call):
            execution.awaited.add(id(node.value))
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            _Scope(node, execution).run(node.body, {})
    return execution


def resolver_for(function: object) -> Resolver:
    def resolver(path: tuple[str, ...]) -> object | None:
        resolved, value = resolve(function, path)
        return value if resolved else None

    return resolver


__all__ = [
    "Execution",
    "Resolver",
    "execution_of",
    "other_bound_names",
    "parallel_receiver",
    "resolver_for",
]
