from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from motif.agent.sdk import Context, Diagnostic, ReleaseDecision, ReleaseResult, block

__all__ = ["Draft", "Refined", "revise_until_released"]

MODULE = "recipes/iterative_refinement.py"

type Draft = Callable[[tuple[Diagnostic, ...]], Awaitable[Any]]


@dataclass(frozen=True)
class Refined:
    release: ReleaseResult
    rounds: int
    feedback: tuple[tuple[str, ...], ...]

    @property
    def released(self) -> bool:
        return self.release.decision is ReleaseDecision.RELEASE


@block(
    role="iterative_refinement",
    description="Draft again with the release gate's diagnostics while the decision is revise",
)
async def revise_until_released(
    ctx: Context,
    draft: Draft,
    *,
    evidence: Sequence[Any] = (),
    attempts: int = 3,
) -> Refined:
    if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 1:
        raise ValueError(f"{MODULE}: attempts: must be at least 1")
    if not callable(draft):
        raise ValueError(f"{MODULE}: draft: must be an async function of the diagnostics")
    diagnostics: tuple[Diagnostic, ...] = ()
    feedback: list[tuple[str, ...]] = []
    for round_number in range(1, attempts + 1):
        release = await ctx.release(await draft(diagnostics), evidence=evidence)
        if release.decision is not ReleaseDecision.REVISE or round_number == attempts:
            break
        diagnostics = release.diagnostics
        feedback.append(tuple(diagnostic.code for diagnostic in diagnostics))
    ctx.annotate("refinement", release.decision.value)
    return Refined(release, round_number, tuple(feedback))
