import functools
import inspect
from collections.abc import Awaitable, Callable
from typing import Any

from motif.agent.core.assurance.receipt import Diagnostic, Verdict, VerificationResult
from motif.agent.core.digest import Snapshot
from motif.agent.sdk.errors import SdkError

MODULE = "app/checks.py"

CheckResult = bool | str | Verdict | VerificationResult
CheckFunction = Callable[[Any, list[Any]], CheckResult | Awaitable[CheckResult]]
Outcome = Verdict | VerificationResult


def failed_code(dimension: str) -> str:
    return f"{dimension}_failed"


def outcome_of(produced: object, dimension: str, name: str) -> Outcome:
    if isinstance(produced, Verdict | VerificationResult):
        return produced
    if produced is True:
        return Verdict.PASS
    if produced is False:
        code = failed_code(dimension)
    elif isinstance(produced, str):
        code = produced or failed_code(dimension)
    else:
        raise SdkError(
            f"{MODULE}: check: '{name}' returned {type(produced).__name__}; "
            "return bool, str, Verdict or VerificationResult"
        )
    return VerificationResult(Verdict.FAIL, (Diagnostic(code, target=dimension),))


def adapt_check(
    function: CheckFunction, dimension: str
) -> Callable[[Snapshot, tuple[Snapshot, ...]], Awaitable[Outcome]]:
    name = getattr(function, "__name__", repr(function))

    @functools.wraps(function)
    async def check(subject: Snapshot, evidence: tuple[Snapshot, ...]) -> Outcome:
        produced = function(subject.value, [item.value for item in evidence])
        if inspect.isawaitable(produced):
            produced = await produced
        return outcome_of(produced, dimension, name)

    return check
