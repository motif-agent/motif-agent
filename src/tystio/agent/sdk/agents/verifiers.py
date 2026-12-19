import functools
import inspect
from collections.abc import Awaitable, Callable
from typing import Any, cast

from tystio.agent.kernel.digest import Snapshot
from tystio.agent.kernel.dimensions import is_dimension_id
from tystio.agent.kernel.receipts import Diagnostic, Verdict, VerificationResult
from tystio.agent.ports.verification import VerificationCalls
from tystio.agent.sdk.agents.nodes import NodeKind, NodeSpec, location_of, mark_node, node_id_of
from tystio.agent.sdk.agents.verifier_shape import is_mediated
from tystio.agent.sdk.errors import SdkError

MODULE = "sdk/agents/verifiers.py"


VerifierOutcome = Verdict | VerificationResult


MediatedCheck = Callable[
    [VerificationCalls, Snapshot, tuple[Snapshot, ...]],
    VerifierOutcome | Awaitable[VerifierOutcome],
]


RuleCheck = Callable[[Snapshot, tuple[Snapshot, ...]], VerifierOutcome | Awaitable[VerifierOutcome]]


class FunctionVerifier:
    def __init__(
        self,
        function: MediatedCheck | RuleCheck,
        dimension: str,
        verifier_id: str,
        version: str,
        *,
        description: str | None = None,
        mediated: bool | None = None,
        needs_evidence: bool = False,
        uses_evidence: bool = True,
    ) -> None:
        if not is_dimension_id(dimension):
            raise SdkError(
                f"{MODULE}: verifier: '{verifier_id}': dimension {dimension!r} must be "
                "'<namespace>.<name>' in lowercase, such as 'answer.present'"
            )
        if needs_evidence and not uses_evidence:
            raise SdkError(
                f"{MODULE}: verifier: '{verifier_id}' cannot need evidence and "
                "declare uses_evidence=False"
            )
        functools.update_wrapper(cast(Any, self), function)
        self.verifier_id = verifier_id
        self.verifier_version = version
        self.dimension_id = dimension
        self.mediated = is_mediated(function, declared=mediated)
        self.needs_evidence = needs_evidence
        self.uses_evidence = uses_evidence
        self._function = function
        mark_node(
            self,
            NodeSpec(
                NodeKind.VERIFIER,
                node_id_of(function),
                function.__name__,
                description=description,
                dimension=dimension,
                verifier_id=verifier_id,
                verifier_version=version,
                location=location_of(function),
            ),
        )

    async def verify(
        self, calls: VerificationCalls, subject: Snapshot, evidence: tuple[Snapshot, ...]
    ) -> VerifierOutcome:
        if self.needs_evidence and not evidence:
            return VerificationResult(
                Verdict.UNKNOWN, (Diagnostic("evidence_missing", target=self.dimension_id),)
            )
        if self.mediated:
            produced = cast(MediatedCheck, self._function)(calls, subject, evidence)
        else:
            produced = cast(RuleCheck, self._function)(subject, evidence)
        if inspect.isawaitable(produced):
            return await produced
        return produced


def verifier(
    dimension: str,
    *,
    verifier_id: str | None = None,
    version: str = "1",
    description: str | None = None,
    mediated: bool | None = None,
    needs_evidence: bool = False,
    uses_evidence: bool = True,
) -> Callable[[MediatedCheck | RuleCheck], FunctionVerifier]:
    def decorate(function: MediatedCheck | RuleCheck) -> FunctionVerifier:
        return FunctionVerifier(
            function,
            dimension,
            verifier_id or function.__name__,
            version,
            description=description,
            mediated=mediated,
            needs_evidence=needs_evidence,
            uses_evidence=uses_evidence,
        )

    return decorate


__all__ = ["FunctionVerifier", "verifier"]
