from tystio.agent.kernel.effects.errors import IllegalTransition
from tystio.agent.kernel.effects.state import LEGAL_TRANSITIONS, EffectState


def require_legal_transition(
    module: str, effect_id: str, current: EffectState, state: EffectState
) -> None:
    """Refuse a journal write that does not follow LEGAL_TRANSITIONS from ``current``."""
    if state not in LEGAL_TRANSITIONS[current]:
        raise IllegalTransition(
            f"{module}: effect: '{effect_id}' cannot go from {current} to {state}"
        )


__all__ = ["require_legal_transition"]
