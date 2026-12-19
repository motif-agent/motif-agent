from collections.abc import Iterable
from dataclasses import dataclass

from tystio.agent.kernel.dimensions import require_known_dimensions
from tystio.agent.kernel.operation import Route


@dataclass(frozen=True)
class KnownDimensions:
    dimension_ids: frozenset[str]

    def require_known(self, dimension_ids: Iterable[str]) -> None:
        require_known_dimensions(self.dimension_ids, dimension_ids)


@dataclass(frozen=True)
class AnalysisSnapshot:
    verifier_dimensions: frozenset[str]
    required_dimensions: frozenset[str]
    registered_routes: frozenset[Route]
    registry: KnownDimensions


__all__ = [
    "AnalysisSnapshot",
    "KnownDimensions",
]
