import re
from collections.abc import Collection, Iterable

DIMENSION_PATTERN = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


class RegistryError(Exception): ...


def require_known_dimensions(known: Collection[str], dimension_ids: Iterable[str]) -> None:
    unknown = sorted(set(dimension_ids) - set(known))
    if unknown:
        raise RegistryError(f"core/assurance/registry.py: dimensions: unknown {unknown}")


class AssuranceRegistry:
    def __init__(self) -> None:
        self._namespace_owners: dict[str, str] = {}
        self._dimensions: dict[str, bool] = {}

    def register(
        self, dimension_id: str, *, owner: str, allows_not_applicable: bool = False
    ) -> None:
        if not DIMENSION_PATTERN.fullmatch(dimension_id):
            raise RegistryError(
                f"core/assurance/registry.py: dimension: '{dimension_id}' must be "
                "'<namespace>.<name>'"
            )
        namespace = dimension_id.split(".", 1)[0]
        current_owner = self._namespace_owners.setdefault(namespace, owner)
        if current_owner != owner:
            raise RegistryError(
                f"core/assurance/registry.py: namespace: '{namespace}' is owned by "
                f"'{current_owner}'"
            )
        if dimension_id in self._dimensions:
            raise RegistryError(
                f"core/assurance/registry.py: dimension: '{dimension_id}' is already registered"
            )
        self._dimensions[dimension_id] = allows_not_applicable

    def require_known(self, dimension_ids: Iterable[str]) -> None:
        require_known_dimensions(self._dimensions.keys(), dimension_ids)

    def known_dimensions(self) -> frozenset[str]:
        return frozenset(self._dimensions)

    def allows_not_applicable(self, dimension_id: str) -> bool:
        self.require_known([dimension_id])
        return self._dimensions[dimension_id]
