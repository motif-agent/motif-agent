import ast
import inspect
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any

import motif.agent.ext.viewer  # noqa: F401 -- names the 'viewer' extra when it is missing
from motif.agent.core.mediation.kernel import MODEL_ACTION, OperationKind, Route
from motif.agent.ext.analysis.flow import (
    Execution,
    Resolver,
    execution_of,
    other_bound_names,
    resolver_for,
)
from motif.agent.sdk.agents.nodes import NodeKind, node_spec_of
from motif.viewer.analysis import (
    Certainty,
    FunctionNode,
    dotted_path,
    first_line_of,
)

MODULE = "ext/analysis/facts.py"

FOLLOWED_HELPER_DEPTH = 1
FRAMEWORK_STRING_CONSTANTS = MappingProxyType({"MODEL_ACTION": MODEL_ACTION})
VERIFICATION_CALL_KINDS = MappingProxyType(
    {"invoke": OperationKind.MODEL_CALL, "lookup": OperationKind.INVOKE}
)
AGENT_DECORATOR = "agent"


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


def _string_literal(node: ast.expr | None, constants: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def _imported_framework_constants(node: ast.ImportFrom) -> dict[str, str]:
    if node.module is None or node.module.split(".")[:2] != ["motif", "agent"]:
        return {}
    return {
        alias.asname or alias.name: FRAMEWORK_STRING_CONSTANTS[alias.name]
        for alias in node.names
        if alias.name in FRAMEWORK_STRING_CONSTANTS
    }


def _binding_counts(tree: ast.Module) -> Counter[str]:
    bound: Counter[str] = Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound[node.id] += 1
        elif isinstance(node, ast.arg):
            bound[node.arg] += 1
        for name in other_bound_names(node):
            if name is not None:
                bound[name] += 1
    return bound


def module_string_constants(tree: ast.Module) -> dict[str, str]:
    """Names bound exactly once in the whole module, at module level, to a string literal."""
    bound = _binding_counts(tree)
    found = _module_string_literals(tree)
    return {name: value for name, value in found.items() if bound[name] == 1}


def _module_string_literals(tree: ast.Module) -> dict[str, str]:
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


class FactCollector:
    def __init__(
        self,
        file: str,
        helpers: dict[str, FunctionNode],
        constants: dict[str, str],
        execution: Execution,
        *,
        resolver: Resolver | None = None,
    ) -> None:
        self._file = file
        self._constants = constants
        self._helpers = helpers
        self._execution = execution
        self._resolver = resolver

    def collect(
        self, function: FunctionNode, context_name: str, depth: int, via: tuple[str, ...]
    ) -> list[CallFact]:
        handled: set[int] = set()
        facts: list[CallFact] = []
        nodes = list(ast.walk(function))
        for node in nodes:
            if isinstance(node, ast.Call):
                facts.extend(self._facts_of_call(node, context_name, depth, via, handled=handled))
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
        *,
        handled: set[int],
    ) -> list[CallFact]:
        function = call.func
        if (
            isinstance(function, ast.Attribute)
            and isinstance(function.value, ast.Name)
            and function.value.id == context_name
        ):
            handled.add(id(function.value))
            return self.context_method_facts(call, function.attr, via, context_name)
        facts = self._agent_call_facts(call, context_name, via)
        if isinstance(function, ast.Name) and function.id in self._helpers:
            facts += self._helper_facts(
                call, function.id, context_name, depth, via=via, handled=handled
            )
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
                awaited=self._execution.runs(call, context_name),
                target=path,
            )
        ]

    def context_method_facts(
        self, call: ast.Call, method: str, via: tuple[str, ...], context_name: str | None
    ) -> list[CallFact]:
        if method in IGNORED_CONTEXT_METHODS:
            return []
        build = UNDERSTOOD_CONTEXT_METHODS.get(method)
        if build is None:
            reason = f"context method '{method}' is not understood"
            return [self._unresolved(FactKind.CONTEXT_USE, call, reason, via)]
        awaited = self._execution.runs(call, context_name)
        return [replace(build(self, call, via), awaited=awaited)]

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
        reason = self._execution.parallel_reasons.get(id(call))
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
        where = location or self._location(call)
        if resource is None or action is None:
            reason = "call resource and action are not both string literals"
            return CallFact(FactKind.CALL, where, unresolved_reason=reason, via=via)
        return CallFact(
            FactKind.CALL,
            where,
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
        *,
        via: tuple[str, ...],
        handled: set[int],
    ) -> list[CallFact]:
        helper = self._helpers[helper_name]
        tool = _tool_decorator(helper)
        if tool is not None:
            return self._tool_facts(call, tool, context_name, via, handled=handled)
        bound_names, escapes = _context_bindings(call, helper, context_name, handled)
        facts = [
            self._unresolved(
                FactKind.CONTEXT_USE,
                call,
                f"helper '{helper_name}' receives the context through {escape}",
                via,
            )
            for escape in escapes
        ]
        for bound_name in bound_names:
            if depth + 1 > FOLLOWED_HELPER_DEPTH:
                reason = (
                    f"helper '{helper_name}' is deeper than the followed depth "
                    f"{FOLLOWED_HELPER_DEPTH}"
                )
                facts.append(self._unresolved(FactKind.CONTEXT_USE, call, reason, via))
            else:
                facts.extend(self.collect(helper, bound_name, depth + 1, (*via, helper_name)))
        helper_runs = not isinstance(helper, ast.AsyncFunctionDef) or self._execution.runs(
            call, context_name
        )
        if helper_runs:
            return facts
        return [replace(fact, awaited=False) for fact in facts]

    def _tool_facts(
        self,
        call: ast.Call,
        tool: ast.Call,
        context_name: str,
        via: tuple[str, ...],
        *,
        handled: set[int],
    ) -> list[CallFact]:
        context = call.args[0] if call.args else None
        if not isinstance(context, ast.Name) or context.id != context_name:
            return []
        handled.add(id(context))
        fact = self._call_fact(tool, via, self._location(call))
        return [replace(fact, awaited=self._execution.runs(call, context_name))]


def _context_bindings(
    call: ast.Call, helper: FunctionNode, context_name: str, handled: set[int]
) -> tuple[list[str], list[str]]:
    """Return the helper parameters bound to the context and the catch-alls that receive it."""
    parameters = [*helper.args.posonlyargs, *helper.args.args]
    keyword_names = {parameter.arg for parameter in [*helper.args.args, *helper.args.kwonlyargs]}
    bound_names: list[str] = []
    escapes: list[str] = []
    for position, argument in enumerate(call.args):
        if isinstance(argument, ast.Name) and argument.id == context_name:
            handled.add(id(argument))
            if position < len(parameters):
                bound_names.append(parameters[position].arg)
            else:
                escapes.append("*args")
    for keyword in call.keywords:
        value = keyword.value
        if keyword.arg and isinstance(value, ast.Name) and value.id == context_name:
            handled.add(id(value))
            if keyword.arg in keyword_names:
                bound_names.append(keyword.arg)
            else:
                escapes.append("**kwargs")
    return bound_names, escapes


UNDERSTOOD_CONTEXT_METHODS = MappingProxyType(
    {
        "verify": FactCollector._verify_fact,
        "invoke": FactCollector._invoke_fact,
        "call": FactCollector._call_fact,
        "release": FactCollector._release_fact,
        "tool": FactCollector._tool_fact,
        "model": FactCollector._model_fact,
        "parallel": FactCollector._parallel_fact,
        "delegate": FactCollector._delegate_fact,
    }
)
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


def _decorator_names(helper: FunctionNode) -> set[str | None]:
    return {_decorator_name(decorator) for decorator in helper.decorator_list}


def _tool_decorator(helper: FunctionNode) -> ast.Call | None:
    if _decorator_names(helper) & {AGENT_DECORATOR, "block"}:
        return None
    for decorator in helper.decorator_list:
        if isinstance(decorator, ast.Call) and _decorator_name(decorator) == "register":
            return decorator
    return None


def _find_agent(
    tree: ast.Module, agent_name: str, file: str, first_line: int | None
) -> FunctionNode:
    found = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name == agent_name
        and (first_line is None or first_line_of(node) == first_line)
    ]
    if not found:
        raise AnalysisError(f"{MODULE}: {file}: agent function '{agent_name}' not found")
    if len(found) > 1:
        raise AnalysisError(
            f"{MODULE}: {file}: agent function '{agent_name}' is defined {len(found)} times "
            "and the definition that runs is not known"
        )
    return found[0]


def facts_from_source(
    source: str,
    file: str,
    agent_name: str,
    resolver: Resolver | None = None,
    *,
    first_line: int | None = None,
) -> AgentFacts:
    """Without ``first_line`` a name defined more than once is refused as ambiguous."""
    tree = ast.parse(source, filename=file)
    agent = _find_agent(tree, agent_name, file, first_line)
    parameters = [*agent.args.posonlyargs, *agent.args.args]
    if not parameters:
        raise AnalysisError(f"{MODULE}: {file}: agent '{agent_name}' has no context parameter")
    helpers: dict[str, FunctionNode] = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name != agent_name
    }
    collector = FactCollector(
        file, helpers, module_string_constants(tree), execution_of(tree), resolver=resolver
    )
    facts = collector.collect(agent, parameters[0].arg, 0, ())
    ordered = tuple(sorted(facts, key=lambda fact: fact.location.line))
    return AgentFacts(agent_name, SourceLocation(file, agent.lineno), ordered)


@dataclass(frozen=True)
class FunctionSource:
    function: Any
    file: str
    text: str
    first_line: int


def function_source(function: Callable[..., Any]) -> FunctionSource:
    """The unwrapped function, its source file and the first line of the definition that runs."""
    target = inspect.unwrap(function)
    code = getattr(target, "__code__", None)
    try:
        file = inspect.getsourcefile(target)
    except TypeError:
        file = None
    if file is None or code is None:
        name = getattr(target, "__qualname__", repr(target))
        raise AnalysisError(f"{MODULE}: {name}: source file is not available")
    text = Path(file).read_text(encoding="utf-8")
    return FunctionSource(target, file, text, code.co_firstlineno)


def facts_of(agent: Callable[..., Any]) -> AgentFacts:
    found = function_source(agent)
    return facts_from_source(
        found.text,
        found.file,
        found.function.__name__,
        resolver_for(found.function),
        first_line=found.first_line,
    )


__all__ = [
    "AWAITABLE_FACT_KINDS",
    "CORE_CONTEXT_METHODS",
    "DECLARED_API_METHODS",
    "FOLLOWED_HELPER_DEPTH",
    "ROUTE_FACT_KINDS",
    "AgentFacts",
    "AnalysisError",
    "CallFact",
    "Certainty",
    "EdgeKind",
    "FactCollector",
    "FactKind",
    "FunctionSource",
    "SourceLocation",
    "facts_from_source",
    "facts_of",
    "function_source",
    "module_string_constants",
]
