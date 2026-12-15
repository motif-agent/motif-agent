import os
from collections import OrderedDict

from motif.agent.core.checks import is_count
from motif.agent.core.effects.errors import (
    EffectAlreadyRecorded,
    IllegalTransition,
    JournalUnavailable,
)
from motif.agent.core.effects.ids import GENERATION_SEPARATOR, call_run_key, generation_id
from motif.agent.core.effects.journal import EffectMeta
from motif.agent.core.effects.state import (
    DISCARDABLE_CALL_STATES,
    LEGAL_TRANSITIONS,
    SETTLED_STATES,
    UNFINISHED_STATES,
    EffectState,
)

MODULE = "core/effects/memory.py"


class InMemoryJournal:
    durable = False
    process_local = True

    def __init__(self, max_settled: int | None = None) -> None:
        if max_settled is not None and (not is_count(max_settled) or max_settled < 1):
            raise ValueError(f"{MODULE}: InMemoryJournal: max_settled must be at least 1")
        self._max_settled = max_settled
        self._settled: OrderedDict[str, None] = OrderedDict()
        self._histories: dict[str, list[EffectState]] = {}
        self._meta: dict[str, EffectMeta] = {}
        self._call_ids: dict[str, set[str]] = {}
        self._owner_pid = os.getpid()

    @property
    def owner_pid(self) -> int:
        return self._owner_pid

    def _require_owner_process(self) -> None:
        if os.getpid() != self._owner_pid:
            raise JournalUnavailable(
                f"{MODULE}: InMemoryJournal: created in process "
                f"{self._owner_pid} but used in process {os.getpid()}; a forked copy cannot "
                "see effects recorded by other processes, so duplicates would not be "
                "detected; build the runtime after the fork or configure a shared durable "
                "journal"
            )

    def check_begin(self, effect_id: str) -> None:
        self._require_owner_process()
        if effect_id in self._histories:
            raise EffectAlreadyRecorded(effect_id, module=MODULE)

    def check_append(self, effect_id: str, state: EffectState) -> None:
        current = self._histories[effect_id][-1]
        if state not in LEGAL_TRANSITIONS[current]:
            raise IllegalTransition(
                f"{MODULE}: effect: '{effect_id}' cannot go from {current} to {state}"
            )

    def begin(self, effect_id: str, meta: EffectMeta) -> None:
        self.check_begin(effect_id)
        self._histories[effect_id] = [EffectState.INTENT_RECORDED]
        self._meta[effect_id] = meta
        run_key = call_run_key(effect_id)
        if run_key is not None:
            self._call_ids.setdefault(run_key, set()).add(effect_id)

    def call_run_keys(self) -> tuple[str, ...]:
        """The run keys that still hold per-call effects, in no particular order."""
        return tuple(self._call_ids)

    def effect_ids(self) -> tuple[str, ...]:
        """Every effect id held, in the order the effects began."""
        return tuple(self._histories)

    def discard_settled_calls(self, run_key: str) -> int:
        effect_ids = self._call_ids.pop(run_key, None)
        if not effect_ids:
            return 0
        kept: set[str] = set()
        for effect_id in effect_ids:
            history = self._histories.get(effect_id)
            if history is None:
                continue
            if history[-1] in DISCARDABLE_CALL_STATES and not self._in_generation_chain(effect_id):
                self._forget(effect_id)
            else:
                kept.add(effect_id)
        if kept:
            self._call_ids.setdefault(run_key, set()).update(kept)
        return len(effect_ids) - len(kept)

    def append(self, effect_id: str, state: EffectState) -> None:
        self.check_append(effect_id, state)
        self._histories[effect_id].append(state)
        if self._max_settled is None:
            return
        if state in SETTLED_STATES:
            self._settled[effect_id] = None
            self._settled.move_to_end(effect_id)
            self._drop_oldest_settled(self._max_settled)
        else:
            self._settled.pop(effect_id, None)

    @property
    def max_settled(self) -> int | None:
        return self._max_settled

    def _in_generation_chain(self, effect_id: str) -> bool:
        # Why: effect_slot walks generations from the base id and stops at the first gap;
        # forgetting a member hides the newer ones and lets the same intent run again.
        return GENERATION_SEPARATOR in effect_id or (generation_id(effect_id, 1) in self._histories)

    def _forget(self, effect_id: str) -> None:
        del self._histories[effect_id]
        self._meta.pop(effect_id, None)
        self._settled.pop(effect_id, None)

    def _drop_oldest_settled(self, limit: int) -> None:
        while len(self._settled) > limit:
            effect_id, _ = self._settled.popitem(last=False)
            if self._in_generation_chain(effect_id):
                continue
            self._forget(effect_id)
            run_key = call_run_key(effect_id)
            held = self._call_ids.get(run_key) if run_key is not None else None
            if run_key is None or held is None:
                continue
            held.discard(effect_id)
            if not held:
                del self._call_ids[run_key]

    def state_of(self, effect_id: str) -> EffectState | None:
        history = self._histories.get(effect_id)
        return history[-1] if history else None

    def meta_of(self, effect_id: str) -> EffectMeta:
        return self._meta[effect_id]

    def history(self, effect_id: str) -> tuple[EffectState, ...]:
        return tuple(self._histories[effect_id])

    def unfinished(self) -> tuple[str, ...]:
        return tuple(
            effect_id
            for effect_id, history in self._histories.items()
            if history[-1] in UNFINISHED_STATES
        )


__all__ = ["InMemoryJournal"]
