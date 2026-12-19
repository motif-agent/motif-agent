import json
from collections.abc import Sequence

import pytest

from block_fakes import EventLog
from tystio.agent.recipes.iterative_refinement import revise_until_released
from tystio.agent.sdk import (
    Diagnostic,
    ReleaseDecision,
    Runtime,
    Snapshot,
    Verdict,
    VerificationResult,
    verifier,
)

SHORT = "reply.short"


@verifier(SHORT, uses_evidence=False)
def short(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if len(json.loads(subject.content)["text"]) <= 10:
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("too_long", "text"),))


def drafts(*texts: str) -> tuple[list[tuple[str, ...]], object]:
    seen: list[tuple[str, ...]] = []

    async def draft(feedback: tuple[Diagnostic, ...]) -> dict[str, str]:
        seen.append(tuple(diagnostic.code for diagnostic in feedback))
        return {"text": texts[min(len(seen), len(texts)) - 1]}

    return seen, draft


def runtime(revisable: bool, log: EventLog | None = None) -> Runtime:
    return Runtime.development(
        verifiers=[short],
        require=[SHORT],
        revisable=[SHORT] if revisable else [],
        observers=[] if log is None else [log],
    )


async def test_a_revise_decision_is_fed_back_until_the_draft_is_released() -> None:
    seen, draft = drafts("a very long first draft", "short")
    log = EventLog()
    async with runtime(True, log).run("refine") as ctx:
        refined = await revise_until_released(ctx, draft)  # type: ignore[arg-type]
    assert refined.released and refined.rounds == 2
    assert refined.release.value == {"text": "short"}
    assert seen == [(), ("too_long",)] and refined.feedback == (("too_long",),)
    assert {"role": "iterative_refinement", "refinement": "release"} in log.block_annotations()


async def test_the_last_attempt_keeps_its_revise_decision() -> None:
    seen, draft = drafts("still far too long")
    async with runtime(True).run("give-up") as ctx:
        refined = await revise_until_released(ctx, draft, attempts=3)  # type: ignore[arg-type]
    assert refined.release.decision is ReleaseDecision.REVISE and refined.rounds == 3
    assert len(seen) == 3 and not refined.released


async def test_a_block_is_final_and_is_never_retried() -> None:
    seen, draft = drafts("not revisable and too long")
    async with runtime(False).run("blocked") as ctx:
        refined = await revise_until_released(ctx, draft)  # type: ignore[arg-type]
    assert refined.release.decision is ReleaseDecision.BLOCK
    assert refined.rounds == 1 and len(seen) == 1


async def no_draft(feedback: tuple[Diagnostic, ...]) -> None:
    return None


@pytest.mark.parametrize(
    ("draft", "attempts", "message"),
    [(no_draft, 0, "attempts: must be at least 1"), ("text", 1, "draft: must be an async")],
)
async def test_inconsistent_arguments_are_refused(
    draft: object, attempts: int, message: str
) -> None:
    async with runtime(True).run("bad") as ctx:
        with pytest.raises(ValueError, match=message):
            await revise_until_released(ctx, draft, attempts=attempts)  # type: ignore[arg-type]
