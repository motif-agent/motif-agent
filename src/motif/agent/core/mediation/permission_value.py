from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Permission:
    resource: str
    action: str


def permissions_to_json(permissions: Iterable[Permission]) -> list[list[str]]:
    return sorted([permission.resource, permission.action] for permission in permissions)


__all__ = ["Permission", "permissions_to_json"]
