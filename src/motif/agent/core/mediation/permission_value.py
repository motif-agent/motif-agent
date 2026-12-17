from collections.abc import Iterable
from dataclasses import dataclass

from motif.agent.core.checks import require_nonempty_text

MODULE = "core/mediation/permission_value.py"


@dataclass(frozen=True)
class Permission:
    resource: str
    action: str

    def __post_init__(self) -> None:
        require_nonempty_text(MODULE, "resource", self.resource)
        require_nonempty_text(MODULE, "action", self.action)


def permissions_to_json(permissions: Iterable[Permission]) -> list[list[str]]:
    return sorted([permission.resource, permission.action] for permission in permissions)


__all__ = ["Permission", "permissions_to_json"]
