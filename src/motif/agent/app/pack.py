import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from typing import Any

from motif.agent.app.module import Module
from motif.agent.app.registry import ToolDeclaration
from motif.agent.blocks.names import ROLES
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.naming import require_part, require_verb, split_name

MODULE = "app/pack.py"
ENTRY_POINTS = "motif.packs"
GROUPS = frozenset(
    {"domain", "format", "governance", "integration", "language", "locale", "protocol"}
)
DISTRIBUTIONS = frozenset({"public", "private"})
LANGUAGE = re.compile(r"^[a-z]{2}$")
LOCALE = re.compile(r"^[A-Z]{2}$")
# Standard block subjects (pii, sql, document, ...) and one-word blocks are not pack names.
RESERVED = frozenset(name.split(".")[0] for name in ROLES)


def _codes(values: Iterable[str], pattern: re.Pattern[str], what: str) -> tuple[str, ...]:
    codes = tuple(dict.fromkeys(values))
    for code in codes:
        if not isinstance(code, str) or not pattern.fullmatch(code):
            raise SdkError(f"{MODULE}: {what}: {code!r} is not a two-letter {what[:-1]} code")
    return codes


def _require_base(base: object, name: str, group: str) -> None:
    if not isinstance(base, Pack):
        raise SdkError(f"{MODULE}: extends: {base!r} is not a Pack")
    if base.name != name:
        raise SdkError(
            f"{MODULE}: extends: {name!r} cannot extend {base.name!r}; a pack extends the pack "
            "of its own name, so that the tools they share keep their canonical IDs"
        )
    if base.group != group:
        raise SdkError(f"{MODULE}: extends: {name!r} must keep the group {base.group!r}")


class Pack(Module):
    """A named extension: tools and blocks under ``<pack>.<subject>.<verb>``.

    ``extends`` builds a pack on another of the same name: it starts with every tool, block,
    check and agent of that pack and adds its own. The two ship as separate distributions
    (``distribution`` and ``license`` say which), and an app includes one of them: both share
    the name and the canonical IDs of the tools they have in common, so recipes, policies and
    audit records do not change when an app moves from one to the other.
    """

    def __init__(
        self,
        name: str,
        *,
        group: str,
        languages: Iterable[str] = (),
        locales: Iterable[str] = (),
        license: str | None = None,
        distribution: str = "public",
        requires: Iterable[str] = (),
        calls: Iterable[Any] | None = None,
        extends: "Pack | None" = None,
    ) -> None:
        require_part(name, "pack")
        if name in RESERVED:
            raise SdkError(f"{MODULE}: pack: {name!r} is the name of a standard block")
        if group not in GROUPS:
            raise SdkError(f"{MODULE}: group: {group!r} must be one of {sorted(GROUPS)}")
        if distribution not in DISTRIBUTIONS:
            raise SdkError(
                f"{MODULE}: distribution: {distribution!r} must be one of {sorted(DISTRIBUTIONS)}"
            )
        if license is not None and (not isinstance(license, str) or not license.strip()):
            raise SdkError(f"{MODULE}: license: {license!r} must be an SPDX expression")
        if extends is not None:
            _require_base(extends, name, group)
        super().__init__(name, requires=requires, calls=calls)
        if extends is not None:
            self._declarations = extends.declarations.copy()
        self.extends = extends
        self.group = group
        self.languages = _codes(languages, LANGUAGE, "languages")
        self.locales = _codes(locales, LOCALE, "locales")
        self.license = license
        self.distribution = distribution

    def _canonical(self, name: str, what: str) -> str:
        try:
            parts = split_name(name)
        except SdkError as error:
            raise SdkError(f"{MODULE}: {self.name}: {what}: {error}") from None
        if len(parts) != 3 or parts[0] != self.name:
            raise SdkError(
                f"{MODULE}: {self.name}: {what}: {name!r} must be '{self.name}.<subject>.<verb>'"
            )
        try:
            require_verb(parts[2])
        except SdkError as error:
            raise SdkError(f"{MODULE}: {self.name}: {what}: {error}") from None
        return name

    def _admit_tool(self, declaration: ToolDeclaration) -> None:
        _, resource, action = declaration.registered.route
        if not declaration.named:
            raise SdkError(
                f"{MODULE}: {self.name}: tool: give name='<subject>.<verb>' "
                f"(got {resource}.{action})"
            )
        self._canonical(f"{resource}.{action}", "tool")

    def _admit_block(self, wrapped: Callable[..., Any]) -> None:
        spec = node_spec_of(wrapped)
        role = None if spec is None else spec.role
        if role is None:
            raise SdkError(
                f"{MODULE}: {self.name}: block: give role='{self.name}.<subject>.<verb>'"
            )
        self._canonical(role, "block")


@dataclass(frozen=True)
class FoundPack:
    """An installed pack, found from its ``motif.packs`` entry point and not yet imported."""

    name: str
    target: str
    distribution: str | None


def find_packs() -> tuple[FoundPack, ...]:
    """List installed packs. Nothing is imported: an app uses a pack only by including it."""
    found = (
        FoundPack(point.name, point.value, None if point.dist is None else point.dist.name)
        for point in entry_points(group=ENTRY_POINTS)
    )
    return tuple(sorted(found, key=lambda pack: (pack.name, pack.target)))


def load_pack(found: FoundPack) -> Pack:
    """Import a found pack and check that it is the pack its entry point names."""
    require_part(found.name, "pack")
    value = EntryPoint(found.name, found.target, ENTRY_POINTS).load()
    if not isinstance(value, Pack):
        raise SdkError(f"{MODULE}: {found.name}: {found.target} is not a Pack")
    if value.name != found.name:
        raise SdkError(
            f"{MODULE}: {found.name}: {found.target} is the pack {value.name!r}, "
            "not the one its entry point names"
        )
    return value


__all__ = ["ENTRY_POINTS", "FoundPack", "Pack", "find_packs", "load_pack"]
