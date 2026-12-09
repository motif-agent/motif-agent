import ast
import inspect
from collections.abc import Callable
from dataclasses import dataclass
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
)

from motif.agent.ext.analysis.facts import (
    AnalysisError,
    CallFact,
    FactCollector,
    SourceLocation,
    module_string_constants,
)
from motif.agent.ext.analysis.flow import Execution, Resolver, execution_of, resolver_for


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
        self._facts = FactCollector(file, {}, constants, execution, resolver)
        self._execution = execution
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
                facts = self._facts.context_method_facts(
                    call, function.attr, (), self._context_name
                )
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
            awaited=self._execution.runs(call, self._context_name),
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
    raise AnalysisError(f"ext/analysis/facts.py: {file}: function '{name}' not found")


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
        module_string_constants(tree),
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
        raise AnalysisError(f"ext/analysis/facts.py: {name}: source file is not available")
    source = Path(file).read_text(encoding="utf-8")
    return call_sites_from_source(
        source,
        file,
        target.__name__,
        code.co_firstlineno,
        verification_calls=verification_calls,
        resolver=resolver_for(target),
    )
