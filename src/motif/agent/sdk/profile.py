"""Block settings from the runtime: the caller's argument, then the profile, then the default."""

import weakref
from collections.abc import Callable, Iterable, Mapping
from types import MappingProxyType
from typing import Any, Protocol, Self, runtime_checkable

from motif.agent.core.mediation.kernel import PayloadGuard
from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.naming import require_part, split_name

MODULE = "sdk/profile.py"
JOIN = "+"


_REGISTERED: "weakref.WeakValueDictionary[str, Setting[Any]]" = weakref.WeakValueDictionary()


class Setting[T]:
    """A keyword argument a profile may fill; ``append`` adds; ``enforce`` makes a kernel guard."""

    __slots__ = ("__weakref__", "_check", "append", "enforce", "name", "parameter")

    def __init__(
        self,
        name: str,
        *,
        check: Callable[[T], None] | None = None,
        append: bool = False,
        enforce: Callable[[T], PayloadGuard] | None = None,
    ) -> None:
        parts = split_name(name)
        if len(parts) < 2:
            raise SdkError(f"{MODULE}: setting: {name!r} must be '<subject>.<parameter>'")
        if not isinstance(append, bool):
            raise SdkError(f"{MODULE}: setting {name}: append: must be True or False")
        if name in _REGISTERED:
            raise SdkError(
                f"{MODULE}: setting: {name!r} is already defined; import the Setting that "
                "defines it instead of making another"
            )
        self.name = name
        self.parameter = parts[-1]
        if enforce is not None and not callable(enforce):
            raise SdkError(f"{MODULE}: setting {name}: enforce: must be callable")
        self.append = append
        self.enforce = enforce
        self._check = check
        _REGISTERED[name] = self

    def check(self, value: T) -> None:
        if self._check is None:
            return
        try:
            self._check(value)
        except (TypeError, ValueError) as error:
            raise SdkError(f"{MODULE}: setting {self.name}: {error}") from None

    def __repr__(self) -> str:
        return f"Setting({self.name!r})"


class Profile:
    """Named setting values; the name is recorded in audit events."""

    __slots__ = ("_held", "_values", "name")

    def __init__(self, name: str, values: Mapping[Setting[Any], Any]) -> None:
        require_part(name, what="profile name")
        held: dict[str, Any] = {}
        for setting, value in values.items():
            if not isinstance(setting, Setting):
                raise SdkError(f"{MODULE}: profile {name}: keys must be Setting objects")
            setting.check(value)
            held[setting.name] = value
        self.name = name
        self._values = MappingProxyType(held)
        self._held = tuple(values)

    @property
    def settings(self) -> frozenset[str]:
        return frozenset(self._values)

    def __contains__(self, setting: Setting[Any]) -> bool:
        return setting.name in self._values

    def get[T](self, setting: Setting[T]) -> T:
        try:
            value: T = self._values[setting.name]
        except KeyError:
            raise SdkError(f"{MODULE}: profile {self.name}: has no {setting.name}") from None
        return value

    def guards(self) -> tuple[PayloadGuard, ...]:
        """The kernel guards of the settings that declare ``enforce``."""
        return tuple(
            setting.enforce(self._values[setting.name])
            for setting in self._held
            if setting.enforce is not None
        )

    @classmethod
    def merge(cls, *profiles: "Profile") -> Self:
        """One profile holding every setting of ``profiles``; a setting in two is refused."""
        if not profiles:
            raise SdkError(f"{MODULE}: merge: give at least one profile")
        values: dict[str, Any] = {}
        owners: dict[str, str] = {}
        for profile in profiles:
            for setting, value in profile._values.items():
                if setting in owners:
                    raise SdkError(
                        f"{MODULE}: merge: {setting} is set by both {owners[setting]} and "
                        f"{profile.name}; merge profiles that set different things"
                    )
                values[setting], owners[setting] = value, profile.name
        merged = cls.__new__(cls)
        merged.name = JOIN.join(profile.name for profile in profiles)
        merged._values = MappingProxyType(values)
        merged._held = tuple(setting for profile in profiles for setting in profile._held)
        return merged

    def __repr__(self) -> str:
        return f"Profile({self.name!r}, settings={sorted(self._values)})"


@runtime_checkable
class Profiled(Protocol):
    """A verifier that takes settings from the runtime's profile, as a block does."""

    def with_profile(self, profile: Profile) -> Any: ...


def _configured[V](verifiers: Iterable[V], profile: Profile | None) -> tuple[V, ...]:
    if profile is None:
        return tuple(verifiers)
    return tuple(
        verifier.with_profile(profile) if isinstance(verifier, Profiled) else verifier
        for verifier in verifiers
    )


__all__ = ["Profile", "Profiled", "Setting"]
