import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from typing import Any

from tystio.agent.app.module import Module
from tystio.agent.app.registry import ToolDeclaration
from tystio.agent.blocks.standard import standard_names
from tystio.agent.kernel.checks import require_nonempty_text
from tystio.agent.kernel.permission_value import Permission
from tystio.agent.sdk.agents.nodes import node_spec_of
from tystio.agent.sdk.errors import SdkError
from tystio.agent.sdk.naming import require_part, require_verb, split_name

MODULE = "app/pack.py"
ENTRY_POINTS = "tystio.packs"
GROUPS = frozenset(
    {"domain", "format", "governance", "integration", "language", "locale", "protocol"}
)
LANGUAGE = re.compile(r"^[a-z]{2}$")
LOCALE = re.compile(r"^[A-Z]{2}$")
RESERVED = frozenset(name.split(".")[0] for name in standard_names())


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
    """Tools and blocks named ``<pack>.<subject>.<verb>``; ``extends`` adds to a same-named pack."""

    def __init__(
        self,
        name: str,
        *,
        group: str,
        languages: Iterable[str] = (),
        locales: Iterable[str] = (),
        license: str | None = None,
        requires: Iterable[str] = (),
        calls: Iterable[Any] | None = None,
        extends: "Pack | None" = None,
    ) -> None:
        require_part(name, what="pack")
        if name in RESERVED:
            raise SdkError(f"{MODULE}: pack: {name!r} is the name of a standard block")
        if group not in GROUPS:
            raise SdkError(f"{MODULE}: group: {group!r} must be one of {sorted(GROUPS)}")
        if license is not None and (not isinstance(license, str) or not license.strip()):
            raise SdkError(f"{MODULE}: license: {license!r} must be an SPDX expression")
        if extends is not None:
            _require_base(extends, name, group)
        codes = _codes(languages, LANGUAGE, "languages"), _codes(locales, LOCALE, "locales")
        super().__init__(name, requires=requires, calls=calls)
        self._extended = False
        if extends is not None:
            self._declarations = extends.declarations.copy()
            extends._extended = True
        self.extends = extends
        self.group = group
        self.languages, self.locales = codes
        self.license = license

    def permissions(self, *names: str) -> tuple[Permission, ...]:
        """One Permission per named tool ('<subject>.<verb>' or full name), or per tool if none."""
        held = {
            f"{route[1]}.{route[2]}": Permission(route[1], route[2])
            for route in (d.registered.route for d in self.declarations.tools)
        }
        if not names:
            return tuple(held.values())
        chosen: dict[str, Permission] = {}
        for name in names:
            full = name if name.startswith(f"{self.name}.") else f"{self.name}.{name}"
            if full not in held:
                raise SdkError(
                    f"{MODULE}: {self.name}: permissions: {name!r} is not a tool of this pack; "
                    f"it has {sorted(held)}"
                )
            chosen[full] = held[full]
        return tuple(chosen.values())

    def _ensure_open(self, what: str) -> None:
        """A pack that another extends is closed, so the extension sees all of it."""
        if self._extended:
            raise SdkError(
                f"{MODULE}: {self.name}: {what}: this pack is already extended; register "
                "everything on it before Pack(extends=...), or on the extending pack"
            )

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
    name: str
    target: str
    distribution: str | None

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "name", self.name)
        require_nonempty_text(MODULE, "target", self.target)


def find_packs() -> tuple[FoundPack, ...]:
    """List installed packs without importing them."""
    found = (
        FoundPack(point.name, point.value, None if point.dist is None else point.dist.name)
        for point in entry_points(group=ENTRY_POINTS)
    )
    return tuple(sorted(found, key=lambda pack: (pack.name, pack.target)))


def load_pack(found: FoundPack) -> Pack:
    """Import a found pack and check that it is the pack its entry point names."""
    require_part(found.name, what="pack")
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
