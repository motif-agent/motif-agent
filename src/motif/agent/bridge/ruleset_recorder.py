import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import astuple, dataclass
from typing import Any, Literal

from motif.agent.bridge.contract import RequestRefused
from motif.agent.bridge.ruleset import (
    DEFAULT_CLIENT_TYPES,
    Endpoint,
    Ruleset,
    ToolRules,
    compile_pattern,
)
from motif.agent.kernel.checks import require_count, require_nonempty_text

MODULE = "bridge/ruleset_recorder.py"
DEFAULT_MAX_ENTRIES = 1000
MAX_NAME_LENGTH = 256
NAMED_FACTS = frozenset({"nested_key", "nested_object", "server_tool"})


@dataclass(frozen=True, order=True)
class Fact:
    kind: str
    method: str
    path: str
    name: str = ""
    inner: str = ""

    def __post_init__(self) -> None:
        for field in ("kind", "method", "path"):
            require_nonempty_text(MODULE, field, getattr(self, field))


@dataclass(frozen=True)
class SegmentRule:
    find: str
    replace_with: str

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "find", self.find)
        require_nonempty_text(MODULE, "replace_with", self.replace_with)


GeneralizeRule = str | SegmentRule


def _generalized(
    path: str, wholes: Sequence[re.Pattern[str]], segments: Sequence[tuple[re.Pattern[str], str]]
) -> tuple[str, bool]:
    for whole in wholes:
        if whole.fullmatch(path):
            return whole.pattern, True
    parts: list[str] = []
    replaced = False
    for segment in path.split("/"):
        replacement = next((text for find, text in segments if find.fullmatch(segment)), None)
        replaced = replaced or replacement is not None
        parts.append(re.escape(segment) if replacement is None else replacement)
    return ("/".join(parts), True) if replaced else (path, False)


def _merge_tools(found: list[ToolRules]) -> ToolRules:
    first = found[0]
    return ToolRules(
        key=first.key,
        kind_field=first.kind_field,
        strip_pattern=first.strip_pattern,
        client_types=frozenset().union(*(rules.client_types for rules in found)),
        untyped_client=any(rules.untyped_client for rules in found),
        server={
            kind: frozenset().union(*(rules.server.get(kind, frozenset()) for rules in found))
            for kind in sorted({kind for rules in found for kind in rules.server})
        },
    )


class RuleRecorder:
    def __init__(
        self,
        *,
        allows_everything: Literal[True],
        max_entries: int = DEFAULT_MAX_ENTRIES,
        tools_key: str = "tools",
        kind_field: str = "type",
        client_types: AbstractSet[str] = DEFAULT_CLIENT_TYPES,
        strip_pattern: str | None = None,
    ) -> None:
        if allows_everything is not True:
            raise ValueError(
                f"{MODULE}: allows_everything: recording allows every request; "
                "pass allows_everything=True to confirm this is a development run"
            )
        require_count(MODULE, "max_entries", max_entries, at_least=1)
        self._max_entries = max_entries
        self._template = ToolRules(
            key=tools_key,
            kind_field=kind_field,
            client_types=client_types,
            strip_pattern=strip_pattern,
        )
        self._facts: set[Fact] = set()
        self._scalar_keys: set[tuple[str, str, str]] = set()

    def __call__(self, described: Mapping[str, Any]) -> None:
        method, path, body = str(described["method"]).upper(), described["path"], described["body"]
        found: set[Fact] = {Fact("path", method, path)}
        scalar: set[str] = set()
        found.update(Fact("beta", method, path, beta) for beta in described.get("betas", ()))
        found.update(
            Fact("query_key", method, path, str(name)) for name, _ in described.get("query") or ()
        )
        if body is None:
            found.add(Fact("bodyless", method, path))
        elif isinstance(body, Mapping):
            for key, value in body.items():
                found.add(Fact("body_key", method, path, key))
                if key == self._template.key:
                    found.update(self._tool_facts(method, path, value))
                elif isinstance(value, Mapping):
                    found.add(Fact("nested_object", method, path, key))
                    found.update(Fact("nested_key", method, path, key, inner) for inner in value)
                else:
                    scalar.add(key)
        self._admit(found)
        self._scalar_keys.update(
            (method, path, key)
            for key in scalar
            if Fact("body_key", method, path, key) in self._facts
        )

    def _tool_facts(self, method: str, path: str, declarations: Any) -> set[Fact]:
        found: set[Fact] = set()
        for declaration in declarations if isinstance(declarations, list) else ():
            classified = self._template.classify(declaration)
            if classified is not None:
                tool_class, name = classified
                found.add(Fact(f"{tool_class}_tool", method, path, name))
        return found

    def _admit(self, found: set[Fact]) -> None:
        for fact in sorted(found):
            if any(len(part) > MAX_NAME_LENGTH for part in astuple(fact)):
                raise RequestRefused(
                    f"{MODULE}: recorder: name is longer than {MAX_NAME_LENGTH} characters"
                )
            if fact.kind in NAMED_FACTS and not fact.name:
                raise RequestRefused(
                    f"{MODULE}: recorder: {fact.kind}: an empty name cannot be written to a ruleset"
                )
        added = found - self._facts
        if len(self._facts) + len(added) > self._max_entries:
            raise RequestRefused(
                f"{MODULE}: recorder: more than {self._max_entries} distinct facts; "
                "raise max_entries or stop recording"
            )
        self._facts |= added

    def snapshot(self) -> tuple[Fact, ...]:
        return tuple(sorted(self._facts))

    def export(self, generalize: Sequence[GeneralizeRule] = ()) -> Ruleset:
        wholes = tuple(
            compile_pattern(rule, "generalize") for rule in generalize if isinstance(rule, str)
        )
        segments = tuple(
            (compile_pattern(rule.find, "generalize"), rule.replace_with)
            for rule in generalize
            if isinstance(rule, SegmentRule)
        )
        for _, replacement in segments:
            compile_pattern(replacement, "generalize")
        grouped: dict[tuple[str, bool, str], list[Endpoint]] = {}
        scalar: dict[tuple[str, bool, str], set[str]] = {}
        paths = {(fact.method, fact.path) for fact in self._facts if fact.kind == "path"}
        for method, path in sorted(paths):
            exported, pattern = _generalized(path, wholes, segments)
            group = (method, pattern, exported)
            grouped.setdefault(group, []).append(
                self._endpoint(method, path, exported, pattern=pattern)
            )
            scalar.setdefault(group, set()).update(
                key for seen, at, key in self._scalar_keys if (seen, at) == (method, path)
            )
        return Ruleset(
            tuple(_merge_endpoints(found, scalar[group]) for group, found in grouped.items())
        )

    def _endpoint(self, method: str, path: str, exported: str, *, pattern: bool) -> Endpoint:
        facts = [fact for fact in self._facts if (fact.method, fact.path) == (method, path)]

        def names(kind: str) -> list[str]:
            return [fact.name for fact in facts if fact.kind == kind]

        nested: dict[str, set[str]] = {}
        for fact in facts:
            if fact.kind == "nested_object":
                nested.setdefault(fact.name, set())
            elif fact.kind == "nested_key":
                nested.setdefault(fact.name, set()).add(fact.inner)
        client = set(names("client_tool"))
        server = set(names("server_tool"))
        untyped = bool(names("untyped_tool"))
        body_keys = frozenset(names("body_key"))
        tools = None
        if client or server or untyped or self._template.key in body_keys:
            tools = ToolRules(
                key=self._template.key,
                kind_field=self._template.kind_field,
                strip_pattern=self._template.strip_pattern,
                client_types=client,
                untyped_client=untyped,
                server={name: frozenset() for name in server},
            )
        return Endpoint(
            method,
            exported,
            pattern=pattern,
            bodyless=bool(names("bodyless")),
            body_keys=body_keys,
            nested_keys=nested,
            betas=frozenset(names("beta")),
            tools=tools,
            query_keys=frozenset(names("query_key")),
        )


def _merge_endpoints(group: list[Endpoint], scalar_keys: set[str]) -> Endpoint:
    first = group[0]
    nested: dict[str, set[str]] = {}
    for endpoint in group:
        for key, inner in endpoint.nested_keys.items():
            if key not in scalar_keys:
                nested.setdefault(key, set()).update(inner)
    tools = [endpoint.tools for endpoint in group if endpoint.tools is not None]
    return Endpoint(
        first.method,
        first.path,
        pattern=first.pattern,
        bodyless=any(endpoint.bodyless for endpoint in group),
        body_keys=frozenset().union(*(endpoint.body_keys for endpoint in group)),
        nested_keys=nested,
        betas=frozenset().union(*(endpoint.betas for endpoint in group)),
        tools=_merge_tools(tools) if tools else None,
        query_keys=frozenset().union(*(endpoint.query_keys for endpoint in group)),
    )


__all__ = ["Fact", "GeneralizeRule", "RuleRecorder", "SegmentRule"]
