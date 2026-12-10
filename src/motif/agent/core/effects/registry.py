import threading
import weakref
from collections import Counter
from typing import Any

from motif.agent.core.effects.ids import EffectIds

MODULE = "core/effects/registry.py"

_IN_FLIGHT: "weakref.WeakKeyDictionary[Any, Counter[str]]" = weakref.WeakKeyDictionary()
_IN_FLIGHT_LOCK = threading.Lock()
_EFFECT_IDS: "weakref.WeakKeyDictionary[Any, dict[str, EffectIds]]" = weakref.WeakKeyDictionary()
_EFFECT_IDS_LOCK = threading.Lock()


def in_flight_for(journal: object) -> "Counter[str]":
    """The process-wide count of calls holding each effect id of ``journal``."""
    with _IN_FLIGHT_LOCK:
        try:
            return _IN_FLIGHT.setdefault(journal, Counter())
        except TypeError:
            raise TypeError(
                f"{MODULE}: in_flight_for: journal must support weak references"
            ) from None


def effect_ids_for(context: Any, label: str) -> EffectIds:
    scope = getattr(context, "effect_id_scope", context)
    run_key = getattr(context, "effect_run_key", None)
    with _EFFECT_IDS_LOCK:
        try:
            per_context = _EFFECT_IDS.setdefault(scope, {})
        except TypeError:
            raise TypeError(
                f"{MODULE}: effect_ids_for: context must support weak references"
            ) from None
        effect_ids = per_context.get(label)
        if effect_ids is None:
            effect_ids = per_context[label] = EffectIds(
                context.run_id, label, run_key=run_key if isinstance(run_key, str) else None
            )
        return effect_ids


__all__ = ["effect_ids_for"]
