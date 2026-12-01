import pytest

from motif.agent.core.assurance.release import ReleaseDecision, ReleaseResult
from motif.agent.core.digest import snapshot_of
from motif.agent.sdk import Verdict
from motif.agent.sdk.release.verification import combine_verdicts, is_shortfall, released_unenforced


@pytest.mark.parametrize(
    ("verdicts", "combined"),
    [
        ([Verdict.PASS, Verdict.FAIL, Verdict.UNKNOWN], Verdict.FAIL),
        ([Verdict.PASS, Verdict.UNKNOWN, Verdict.NOT_APPLICABLE], Verdict.UNKNOWN),
        ([Verdict.PASS, Verdict.NOT_APPLICABLE], Verdict.NOT_APPLICABLE),
        ([Verdict.PASS, Verdict.PASS], Verdict.PASS),
        ([], Verdict.PASS),
    ],
)
def test_the_strictest_verdict_wins(verdicts: list[Verdict], combined: Verdict) -> None:
    assert combine_verdicts(verdicts) is combined


def test_an_unenforced_release_keeps_the_decision_enforcement_would_have_made() -> None:
    judged = ReleaseResult(ReleaseDecision.BLOCK, None, "failed:answer.cited")
    released = released_unenforced(judged, snapshot_of({"text": "x"}))
    assert is_shortfall(judged)
    assert released.decision is ReleaseDecision.RELEASE
    assert released.reason == "unenforced:failed:answer.cited"
    assert released.unenforced is ReleaseDecision.BLOCK
