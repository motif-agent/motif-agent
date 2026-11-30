import ast
import inspect
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from motif.viewer.analysis import (
    Certainty as Certainty,
)
from motif.viewer.analysis import (
    FunctionNode,
    conditional_calls,
    dotted_path,
    find_function,
    resolve,
)

from motif.agent.core.kernel import MODEL_ACTION, OperationKind, Route
from motif.agent.sdk.nodes import NodeKind, node_spec_of

FOLLOWED_HELPER_DEPTH = 1


class AnalysisError(Exception): ...


class FactKind(StrEnum):
    VERIFY = "verify"
    INVOKE = "invoke"
    CALL = "call"
    RELEASE = "release"
    CONTEXT_USE = "context_use"
    TOOL = "tool"
    MODEL = "model"
    PARALLEL = "parallel"
    DELEGATE = "delegate"
    AGENT_CALL = "agent_call"


class EdgeKind(StrEnum):
    CALL = "call"
    DELEGATE = "delegate"
    TOOL = "tool"
    ROUTE = "route"
    DIMENSION = "dimension"


@dataclass(frozen=True)
class SourceLocation:
    file: str
    line: int

    def render(self) -> str:
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class CallFact:
    kind: FactKind
    location: SourceLocation
    dimension: str | None = None
    operation_kind: OperationKind | None = None
    resource: str | None = None
    action: str | None = None
    unresolved_reason: str | None = None
    via: tuple[str, ...] = ()
    awaited: bool = True
    target: tuple[str, ...] = ()

    @property
    def route(self) -> Route | None:
        if self.operation_kind is None or self.resource is None or self.action is None:
            return None
        return (self.operation_kind, self.resource, self.action)


@dataclass(frozen=True)
class AgentFacts:
    agent_name: str
    location: SourceLocation
    facts: tuple[CallFact, ...]


OPERATION_KIND_NAMES = frozenset(OperationKind.__members__)
IGNORED_CONTEXT_METHODS = frozenset({"read", "annotate"})
IGNORED_CONTEXT_ATTRIBUTES = frozenset({"run_id"})
AWAITABLE_FACT_KINDS = frozenset(
    {
        FactKind.VERIFY,
        FactKind.INVOKE,
        FactKind.CALL,
        FactKind.RELEASE,
        FactKind.TOOL,
        FactKind.MODEL,
        FactKind.PARALLEL,
        FactKind.DELEGATE,
        FactKind.AGENT_CALL,
    }
)
ROUTE_FACT_KINDS = frozenset({FactKind.INVOKE, FactKind.CALL, FactKind.TOOL, FactKind.MODEL})
PARALLEL_METHOD = "parallel"
PARALLEL_ARGUMENT_REASON = "parallel arguments must be call expressions, lambdas or plain names"
SPREADABLE_NODES = (ast.List, ast.Tuple, ast.ListComp, ast.GeneratorExp)

FACT_EDGE_KINDS = {
    FactKind.DELEGATE: EdgeKind.DELEGATE,
    FactKind.TOOL: EdgeKind.TOOL,
    FactKind.VERIFY: EdgeKind.DIMENSION,
    FactKind.INVOKE: EdgeKind.ROUTE,
    FactKind.CALL: EdgeKind.ROUTE,
    FactKind.MODEL: EdgeKind.ROUTE,
}

Resolver = Callable[[tuple[str, ...]], object | None]


def _is_parallel_call(node: ast.Call) -> bool:
    function = node.func
    return (
        isinstance(function, ast.Attribute)
        and function.attr == PARALLEL_METHOD
        and isinstance(function.value, ast.Name)
    )


@dataclass(frozen=True)
class _Binding:
    value: ast.expr
    visible: Mapping[str, "_Binding"]


@dataclass
class Execution:
    awaited: set[int] = field(default_factory=set)
    parallel_reasons: dict[int, str] = field(default_factory=dict)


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


def _other_bound_names(node: ast.AST) -> list[str | None]:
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
        self._stores: Counter[str] = Counter()
        self._loads: Counter[str] = Counter()
        for node in ast.walk(root):
            if isinstance(node, ast.Name):
                counter = self._loads if isinstance(node.ctx, ast.Load) else self._stores
                counter[node.id] += 1
            for name in _other_bound_names(node):
                if name is not None:
                    self._stores[name] += 2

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
        elif isinstance(node, ast.Call) and _is_parallel_call(node):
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


def _string_literal(node: ast.expr | None, constants: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


FRAMEWORK_STRING_CONSTANTS = {"MODEL_ACTION": MODEL_ACTION}


def _imported_framework_constants(node: ast.ImportFrom) -> dict[str, str]:
    if node.module is None or node.module.split(".")[:2] != ["motif", "agent"]:
        return {}
    return {
        alias.asname or alias.name: FRAMEWORK_STRING_CONSTANTS[alias.name]
        for alias in node.names
        if alias.name in FRAMEWORK_STRING_CONSTANTS
    }


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            constants.update(_imported_framework_constants(node))
            continue
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            constants[target.id] = value.value
    return constants


def _operation_kind_literal(node: ast.expr | None) -> OperationKind | None:
    if not isinstance(node, ast.Attribute) or node.attr not in OPERATION_KIND_NAMES:
        return None
    owner = node.value
    owner_name = owner.id if isinstance(owner, ast.Name) else getattr(owner, "attr", None)
    if owner_name != "OperationKind":
        return None
    return OperationKind[node.attr]


def _operand(call: ast.Call, position: int, name: str) -> ast.expr | None:
    if any(keyword.arg is None for keyword in call.keywords):
        return None
    if position < len(call.args):
        return call.args[position]
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


VERIFICATION_CALL_KINDS = {"invoke": OperationKind.MODEL_CALL, "lookup": OperationKind.INVOKE}


class _Collector:
    def __init__(
        self,
        file: str,
        helpers: dict[str, FunctionNode],
        constants: dict[str, str],
        execution: Execution,
        resolver: Resolver | None = None,
    ) -> None:
        self._file = file
        self._constants = constants
        self._helpers = helpers
        self._awaited = execution.awaited
        self._parallel_reasons = execution.parallel_reasons
        self._resolver = resolver

    def collect(
        self, function: FunctionNode, context_name: str, depth: int, via: tuple[str, ...]
    ) -> list[CallFact]:
        handled: set[int] = set()
        facts: list[CallFact] = []
        nodes = list(ast.walk(function))
        for node in nodes:
            if isinstance(node, ast.Call):
                facts.extend(self._facts_of_call(node, context_name, depth, via, handled))
            elif isinstance(node, ast.Attribute) and _reads_ignored_attribute(node, context_name):
                handled.add(id(node.value))
        for node in nodes:
            is_stray = (
                isinstance(node, ast.Name) and node.id == context_name and id(node) not in handled
            )
            if is_stray:
                facts.append(
                    self._unresolved(
                        FactKind.CONTEXT_USE,
                        node,
                        "context is used in a way the analyzer does not follow",
                        via,
                    )
                )
        return facts

    def _location(self, node: ast.AST) -> SourceLocation:
        return SourceLocation(self._file, getattr(node, "lineno", 0))

    def _unresolved(
        self, kind: FactKind, node: ast.AST, reason: str, via: tuple[str, ...]
    ) -> CallFact:
        return CallFact(kind, self._location(node), unresolved_reason=reason, via=via)

    def _facts_of_call(
        self,
        call: ast.Call,
        context_name: str,
        depth: int,
        via: tuple[str, ...],
        handled: set[int],
    ) -> list[CallFact]:
        function = call.func
        if (
            isinstance(function, ast.Attribute)
            and isinstance(function.value, ast.Name)
            and function.value.id == context_name
        ):
            handled.add(id(function.value))
            return self.context_method_facts(call, function.attr, via)
        facts = self._agent_call_facts(call, context_name, via)
        if isinstance(function, ast.Name) and function.id in self._helpers:
            facts += self._helper_facts(call, function.id, context_name, depth, via, handled)
        return facts

    def _agent_call_facts(
        self, call: ast.Call, context_name: str, via: tuple[str, ...]
    ) -> list[CallFact]:
        context = call.args[0] if call.args else None
        if not isinstance(context, ast.Name) or context.id != context_name:
            return []
        path, value = self._resolved_target(call.func)
        helper = self._helpers.get(path[0]) if len(path) == 1 else None
        spec = node_spec_of(value)
        declared = helper is not None and AGENT_DECORATOR in _decorator_names(helper)
        if not declared and (spec is None or spec.kind is not NodeKind.AGENT):
            return []
        return [
            CallFact(
                FactKind.AGENT_CALL,
                self._location(call),
                via=via,
                awaited=id(call) in self._awaited,
                target=path,
            )
        ]

    def context_method_facts(
        self, call: ast.Call, method: str, via: tuple[str, ...]
    ) -> list[CallFact]:
        if method in IGNORED_CONTEXT_METHODS:
            return []
        build = UNDERSTOOD_CONTEXT_METHODS.get(method)
        if build is None:
            reason = f"context method '{method}' is not understood"
            return [self._unresolved(FactKind.CONTEXT_USE, call, reason, via)]
        return [replace(build(self, call, via), awaited=id(call) in self._awaited)]

    def verification_calls_facts(self, call: ast.Call, method: str) -> list[CallFact]:
        if method not in VERIFICATION_CALL_KINDS:
            reason = f"verification calls method '{method}' is not understood"
            return [self._unresolved(FactKind.CONTEXT_USE, call, reason, ())]
        resource = _string_literal(_operand(call, 0, "resource"), self._constants)
        action = _string_literal(_operand(call, 1, "action"), self._constants)
        if resource is None or action is None:
            reason = "invoke resource and action are not both string literals"
            return [self._unresolved(FactKind.INVOKE, call, reason, ())]
        return [
            CallFact(
                FactKind.INVOKE,
                self._location(call),
                operation_kind=VERIFICATION_CALL_KINDS[method],
                resource=resource,
                action=action,
            )
        ]

    def _resolved_target(self, node: ast.expr | None) -> tuple[tuple[str, ...], object | None]:
        path = () if node is None else dotted_path(node)
        if not path or self._resolver is None:
            return path, None
        return path, self._resolver(path)

    def _tool_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        path, value = self._resolved_target(_operand(call, 0, "registered"))
        spec = node_spec_of(value)
        if spec is None or spec.kind is not NodeKind.REGISTERED or spec.route is None:
            reason = "tool target is not a registered tool that can be resolved statically"
            return CallFact(
                FactKind.TOOL, self._location(call), unresolved_reason=reason, via=via, target=path
            )
        kind, resource, action = spec.route
        return CallFact(
            FactKind.TOOL,
            self._location(call),
            operation_kind=kind,
            resource=resource,
            action=action,
            via=via,
            target=path,
        )

    def _model_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        name = _string_literal(_operand(call, 0, "name"), self._constants)
        if name is None:
            reason = "model name is not a string literal"
            return self._unresolved(FactKind.MODEL, call, reason, via)
        return CallFact(
            FactKind.MODEL,
            self._location(call),
            operation_kind=OperationKind.MODEL_CALL,
            resource=name,
            action=MODEL_ACTION,
            via=via,
        )

    def _parallel_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        reason = self._parallel_reasons.get(id(call))
        if reason is None and call.keywords:
            reason = "parallel does not take keyword arguments"
        if reason is not None:
            return self._unresolved(FactKind.PARALLEL, call, reason, via)
        return CallFact(FactKind.PARALLEL, self._location(call), via=via)

    def _delegate_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        path, value = self._resolved_target(_operand(call, 0, "agent"))
        spec = node_spec_of(value)
        if spec is None or spec.kind is not NodeKind.AGENT:
            reason = "delegate target is not an agent that can be resolved statically"
            return CallFact(
                FactKind.DELEGATE,
                self._location(call),
                unresolved_reason=reason,
                via=via,
                target=path,
            )
        return CallFact(FactKind.DELEGATE, self._location(call), via=via, target=path)

    def _release_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        return CallFact(FactKind.RELEASE, self._location(call), via=via)

    def _verify_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        dimension = _string_literal(_operand(call, 0, "dimension_id"), self._constants)
        if dimension is None:
            reason = "verify dimension is not a string literal"
            return self._unresolved(FactKind.VERIFY, call, reason, via)
        return CallFact(FactKind.VERIFY, self._location(call), dimension=dimension, via=via)

    def _invoke_fact(self, call: ast.Call, via: tuple[str, ...]) -> CallFact:
        kind = _operation_kind_literal(_operand(call, 0, "kind"))
        resource = _string_literal(_operand(call, 1, "resource"), self._constants)
        action = _string_literal(_operand(call, 2, "action"), self._constants)
        if kind is None or resource is None or action is None:
            reason = "invoke kind, resource and action are not all literals"
            return self._unresolved(FactKind.INVOKE, call, reason, via)
        return CallFact(
            FactKind.INVOKE,
            self._location(call),
            operation_kind=kind,
            resource=resource,
            action=action,
            via=via,
        )

    def _call_fact(
        self, call: ast.Call, via: tuple[str, ...], location: SourceLocation | None = None
    ) -> CallFact:
        resource = _string_literal(_operand(call, 0, "resource"), self._constants)
        action = _string_literal(_operand(call, 1, "action"), self._constants)
        if resource is None or action is None:
            reason = "call resource and action are not both string literals"
            where = location or self._location(call)
            return CallFact(FactKind.CALL, where, unresolved_reason=reason, via=via)
        return CallFact(
            FactKind.CALL,
            location or self._location(call),
            operation_kind=OperationKind.TOOL_CALL,
            resource=resource,
            action=action,
            via=via,
        )

    def _helper_facts(
        self,
        call: ast.Call,
        helper_name: str,
        context_name: str,
        depth: int,
        via: tuple[str, ...],
        handled: set[int],
    ) -> list[CallFact]:
        helper = self._helpers[helper_name]
        tool = _tool_decorator(helper)
        if tool is not None:
            return self._tool_facts(call, tool, context_name, via, handled)
        parameters = [*helper.args.posonlyargs, *helper.args.args]
        bound_names: list[str] = []
        for position, argument in enumerate(call.args):
            if isinstance(argument, ast.Name) and argument.id == context_name:
                handled.add(id(argument))
                if position < len(parameters):
                    bound_names.append(parameters[position].arg)
        for keyword in call.keywords:
            value = keyword.value
            if keyword.arg and isinstance(value, ast.Name) and value.id == context_name:
                handled.add(id(value))
                bound_names.append(keyword.arg)
        facts: list[CallFact] = []
        for bound_name in bound_names:
            if depth + 1 > FOLLOWED_HELPER_DEPTH:
                reason = (
                    f"helper '{helper_name}' is deeper than the followed depth "
                    f"{FOLLOWED_HELPER_DEPTH}"
                )
                facts.append(self._unresolved(FactKind.CONTEXT_USE, call, reason, via))
            else:
                facts.extend(self.collect(helper, bound_name, depth + 1, (*via, helper_name)))
        helper_runs = not isinstance(helper, ast.AsyncFunctionDef) or id(call) in self._awaited
        if helper_runs:
            return facts
        return [replace(fact, awaited=False) for fact in facts]

    def _tool_facts(
        self,
        call: ast.Call,
        tool: ast.Call,
        context_name: str,
        via: tuple[str, ...],
        handled: set[int],
    ) -> list[CallFact]:
        context = call.args[0] if call.args else None
        if not isinstance(context, ast.Name) or context.id != context_name:
            return []
        handled.add(id(context))
        fact = self._call_fact(tool, via, self._location(call))
        return [replace(fact, awaited=id(call) in self._awaited)]


UNDERSTOOD_CONTEXT_METHODS = {
    "verify": _Collector._verify_fact,
    "invoke": _Collector._invoke_fact,
    "call": _Collector._call_fact,
    "release": _Collector._release_fact,
    "tool": _Collector._tool_fact,
    "model": _Collector._model_fact,
    "parallel": _Collector._parallel_fact,
    "delegate": _Collector._delegate_fact,
}
CORE_CONTEXT_METHODS = ("verify", "invoke", "call", "release")
DECLARED_API_METHODS = ("tool", "model", "parallel", "delegate")


def _reads_ignored_attribute(node: ast.Attribute, context_name: str) -> bool:
    return (
        isinstance(node.ctx, ast.Load)
        and node.attr in IGNORED_CONTEXT_ATTRIBUTES
        and isinstance(node.value, ast.Name)
        and node.value.id == context_name
    )


def _decorator_name(decorator: ast.expr) -> str | None:
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


AGENT_DECORATOR = "agent"


def _decorator_names(helper: FunctionNode) -> set[str | None]:
    return {_decorator_name(decorator) for decorator in helper.decorator_list}


def _tool_decorator(helper: FunctionNode) -> ast.Call | None:
    if _decorator_names(helper) & {AGENT_DECORATOR, "block"}:
        return None
    for decorator in helper.decorator_list:
        if isinstance(decorator, ast.Call) and _decorator_name(decorator) == "register":
            return decorator
    return None


def _find_agent(tree: ast.Module, agent_name: str, file: str) -> FunctionNode:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == agent_name:
            return node
    raise AnalysisError(f"ext/analyzer_facts.py: {file}: agent function '{agent_name}' not found")


def facts_from_source(
    source: str, file: str, agent_name: str, resolver: Resolver | None = None
) -> AgentFacts:
    tree = ast.parse(source, filename=file)
    agent = _find_agent(tree, agent_name, file)
    parameters = [*agent.args.posonlyargs, *agent.args.args]
    if not parameters:
        raise AnalysisError(
            f"ext/analyzer_facts.py: {file}: agent '{agent_name}' has no context parameter"
        )
    helpers: dict[str, FunctionNode] = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name != agent_name
    }
    collector = _Collector(
        file, helpers, _module_string_constants(tree), execution_of(tree), resolver
    )
    facts = collector.collect(agent, parameters[0].arg, 0, ())
    ordered = tuple(sorted(facts, key=lambda fact: fact.location.line))
    return AgentFacts(agent_name, SourceLocation(file, agent.lineno), ordered)


def facts_of(agent: Callable[..., Any]) -> AgentFacts:
    agent = inspect.unwrap(agent)
    try:
        file = inspect.getsourcefile(agent)
    except TypeError:
        file = None
    if file is None:
        raise AnalysisError(
            f"ext/analyzer_facts.py: {agent.__name__}: source file is not available"
        )
    source = Path(file).read_text(encoding="utf-8")
    return facts_from_source(source, file, agent.__name__, resolver_for(agent))


@dataclass(frozen=True)
class CallSite:
    expression: str
    name: str | None
    dotted_path: tuple[str, ...]
    awaited: bool
    conditional: bool
    certainty: Certainty
    location: SourceLocation
    fact: CallFact | None = None
    argument_paths: tuple[tuple[str, ...], ...] = ()

    @property
    def edge_kind(self) -> EdgeKind:
        if self.fact is None:
            return EdgeKind.CALL
        return FACT_EDGE_KINDS.get(self.fact.kind, EdgeKind.CALL)


def _argument_paths(call: ast.Call) -> tuple[tuple[str, ...], ...]:
    values = [*call.args, *(keyword.value for keyword in call.keywords)]
    return tuple(path for path in map(dotted_path, values) if path)


class _CallSiteCollector:
    def __init__(
        self,
        file: str,
        context_name: str | None,
        constants: dict[str, str],
        execution: Execution,
        verification_calls: bool,
        resolver: Resolver | None = None,
    ) -> None:
        self._file = file
        self._context_name = context_name
        self._verification_calls = verification_calls
        self._facts = _Collector(file, {}, constants, execution, resolver)
        self._awaited = execution.awaited
        self.sites: list[tuple[int, int, CallSite]] = []

    def record(self, call: ast.Call, conditional: bool) -> None:
        function = call.func
        path = dotted_path(function)
        fact: CallFact | None = None
        if (
            self._context_name is not None
            and isinstance(function, ast.Attribute)
            and path == (self._context_name, function.attr)
        ):
            if self._verification_calls:
                facts = self._facts.verification_calls_facts(call, function.attr)
            else:
                facts = self._facts.context_method_facts(call, function.attr, ())
            if not facts:
                return
            fact = facts[0]
        if fact is not None:
            unresolved = fact.unresolved_reason is not None
        else:
            unresolved = len(path) != 1
        if unresolved:
            certainty = Certainty.UNRESOLVED
        else:
            certainty = Certainty.POSSIBLE if conditional else Certainty.CONFIRMED
        site = CallSite(
            expression=ast.unparse(function),
            name=path[0] if len(path) == 1 else None,
            dotted_path=path,
            awaited=id(call) in self._awaited,
            conditional=conditional,
            certainty=certainty,
            location=SourceLocation(self._file, call.lineno),
            fact=fact,
            argument_paths=_argument_paths(call),
        )
        self.sites.append((call.lineno, call.col_offset, site))


def _find_function(tree: ast.Module, name: str, first_line: int | None, file: str) -> FunctionNode:
    node = find_function(tree, name, first_line)
    if node is not None:
        return node
    raise AnalysisError(f"ext/analyzer_facts.py: {file}: function '{name}' not found")


def _is_instance_method(tree: ast.Module, function: FunctionNode) -> bool:
    is_static = any(
        isinstance(decorator, ast.Name) and decorator.id == "staticmethod"
        for decorator in function.decorator_list
    )
    return not is_static and any(
        isinstance(node, ast.ClassDef) and function in node.body for node in ast.walk(tree)
    )


def call_sites_from_source(
    source: str,
    file: str,
    function_name: str,
    first_line: int | None = None,
    *,
    verification_calls: bool = False,
    resolver: Resolver | None = None,
) -> tuple[CallSite, ...]:
    tree = ast.parse(source, filename=file)
    function = _find_function(tree, function_name, first_line, file)
    parameters = [*function.args.posonlyargs, *function.args.args]
    if _is_instance_method(tree, function):
        parameters = parameters[1:]
    collector = _CallSiteCollector(
        file,
        parameters[0].arg if parameters else None,
        _module_string_constants(tree),
        execution_of(function),
        verification_calls,
        resolver,
    )
    for call, conditional in conditional_calls(function.body):
        collector.record(call, conditional)
    return tuple(site for _, _, site in sorted(collector.sites, key=lambda e: (e[0], e[1])))


def call_graph_facts(
    function: Callable[..., Any], *, verification_calls: bool = False
) -> tuple[CallSite, ...]:
    target = inspect.unwrap(function)
    code = getattr(target, "__code__", None)
    try:
        file = inspect.getsourcefile(target)
    except TypeError:
        file = None
    if file is None or code is None:
        name = getattr(target, "__qualname__", repr(target))
        raise AnalysisError(f"ext/analyzer_facts.py: {name}: source file is not available")
    source = Path(file).read_text(encoding="utf-8")
    return call_sites_from_source(
        source,
        file,
        target.__name__,
        code.co_firstlineno,
        verification_calls=verification_calls,
        resolver=resolver_for(target),
    )
