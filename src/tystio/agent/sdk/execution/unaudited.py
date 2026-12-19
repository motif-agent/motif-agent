from tystio.agent.kernel.effects.state import EffectState
from tystio.agent.sdk.audit.emitter import AuditWriteFailed
from tystio.agent.sdk.errors import EffectError, recorded_certainty

MODULE = "sdk/execution/unaudited.py"


class EffectAuditWriteFailed(AuditWriteFailed, EffectError):
    def __init__(
        self,
        effect_id: str,
        state: EffectState | None,
        missing: str = "the audit sink did not record it",
    ) -> None:
        name = "not readable" if state is None else state.value
        super().__init__(
            f"{MODULE}: audit: effect '{effect_id}' reached state {name} "
            f"(certainty: {recorded_certainty(state).value}) but {missing}; "
            "the journal holds the effect state; do not retry before inspecting it"
        )
        self.effect_id = effect_id
        self.state = state


def effect_unaudited(
    in_flight: BaseException | None, failure: AuditWriteFailed
) -> EffectAuditWriteFailed | None:
    if isinstance(failure, EffectError) or not isinstance(in_flight, EffectError):
        return None
    if in_flight.effect_id is None:
        return None
    return EffectAuditWriteFailed(in_flight.effect_id, in_flight.state)


__all__ = ["EffectAuditWriteFailed", "effect_unaudited"]
