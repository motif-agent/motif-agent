"""Profiles: the settings a runtime gives blocks and verifiers in place of their defaults.

A block declares which of its keyword arguments a profile may fill, each as a ``Setting``:
``@block(role="mask_pii", settings=[patterns])``. The block body never reads the profile; the
``@block`` wrapper fills an argument the caller left out, so the order is the caller's argument,
then the runtime's profile, then the block's own default.

Packs ship profiles: ``Runtime.development(profile=Profile.merge(ko.profile, kr.profile))``.
"""

from collections.abc import Callable, Iterable, Mapping
from types import MappingProxyType
from typing import Any, Protocol, Self, runtime_checkable

from motif.agent.sdk.errors import SdkError
from motif.agent.sdk.naming import require_part, split_name

MODULE = "sdk/profile.py"
JOIN = "+"


class Setting[T]:
    """One keyword argument a profile may fill, named ``<subject>.<parameter>``: ``pii.patterns``.

    ``check`` refuses an unusable value when a profile is made, not when a block first runs.
    """

    __slots__ = ("_check", "name", "parameter")

    def __init__(self, name: str, *, check: Callable[[T], None] | None = None) -> None:
        parts = split_name(name)
        if len(parts) < 2:
            raise SdkError(f"{MODULE}: setting: {name!r} must be '<subject>.<parameter>'")
        self.name = name
        self.parameter = parts[-1]
        self._check = check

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
    """Named setting values, such as Korean rules for dates and personal data.

    The name is recorded in audit events, so a run shows which rules its blocks used.
    """

    __slots__ = ("_values", "name")

    def __init__(self, name: str, values: Mapping[Setting[Any], Any]) -> None:
        for part in name.split(JOIN):
            require_part(part, "profile name")
        held: dict[str, Any] = {}
        for setting, value in values.items():
            if not isinstance(setting, Setting):
                raise SdkError(f"{MODULE}: profile {name}: keys must be Setting objects")
            if setting.name in held:
                raise SdkError(f"{MODULE}: profile {name}: {setting.name} is given twice")
            setting.check(value)
            held[setting.name] = value
        self.name = name
        self._values = MappingProxyType(held)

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
        return merged

    def __repr__(self) -> str:
        return f"Profile({self.name!r}, settings={sorted(self._values)})"


@runtime_checkable
class Profiled(Protocol):
    """A verifier that takes settings from the runtime's profile, as a block does."""

    def with_profile(self, profile: Profile) -> Any: ...


def configured[V](verifiers: Iterable[V], profile: Profile | None) -> tuple[V, ...]:
    """The verifiers, each that takes settings configured from ``profile``."""
    if profile is None:
        return tuple(verifiers)
    return tuple(
        verifier.with_profile(profile) if isinstance(verifier, Profiled) else verifier
        for verifier in verifiers
    )


__all__ = ["Profile", "Profiled", "Setting", "configured"]
