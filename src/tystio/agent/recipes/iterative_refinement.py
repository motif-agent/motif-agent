from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from tystio.agent.kernel.checks import require_count
from tystio.agent.sdk import Context, Diagnostic, ReleaseDecision, ReleaseResult, block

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
    require_count(MODULE, "attempts", attempts, at_least=1)
    if not callable(draft):
        raise ValueError(f"{MODULE}: draft: must be an async function of the diagnostics")
    feedback: list[tuple[str, ...]] = []
    round_number = 1
    release = await ctx.release(await draft(()), evidence=evidence)
    while release.decision is ReleaseDecision.REVISE and round_number < attempts:
        diagnostics = release.diagnostics
        feedback.append(tuple(diagnostic.code for diagnostic in diagnostics))
        round_number += 1
        release = await ctx.release(await draft(diagnostics), evidence=evidence)
    ctx.annotate("refinement", release.decision.value)
    return Refined(release, round_number, tuple(feedback))
