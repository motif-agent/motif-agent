import itertools

from tystio.agent.kernel.checks import is_nonempty_text

MODULE = "kernel/effects/ids.py"

GENERATION_SEPARATOR = "#"
GLOBAL_EFFECT_PREFIX = "g:"
RUN_EFFECT_PREFIX = "r:"
CALL_EFFECT_PREFIX = "c:"
RESERVED_EFFECT_PREFIXES = (GLOBAL_EFFECT_PREFIX, RUN_EFFECT_PREFIX, CALL_EFFECT_PREFIX)
STABLE_RUN_MARK = "="


class GeneratedEffectId(str):
    __slots__ = ()


def generation_id(base_id: str, generation: int) -> str:
    return base_id if generation == 0 else f"{base_id}{GENERATION_SEPARATOR}{generation}"


def effect_id_part(text: str) -> str:
    return text.replace("%", "%25").replace(":", "%3A")


def call_effect_prefix(run_key: str) -> str:
    if not is_nonempty_text(run_key) or ":" in run_key:
        raise ValueError(f"{MODULE}: effect_ids: run key must be non-empty without ':'")
    return f"{CALL_EFFECT_PREFIX}{run_key}:"


def call_run_key(effect_id: str) -> str | None:
    """The run key of a per-call effect id, or None for any other id."""
    if not effect_id.startswith(CALL_EFFECT_PREFIX):
        return None
    return effect_id[len(CALL_EFFECT_PREFIX) :].split(":", 1)[0]


class EffectIds:
    def __init__(self, run_id: str, label: str, *, run_key: str | None = None) -> None:
        if not (is_nonempty_text(run_id) and is_nonempty_text(label)):
            raise ValueError(f"{MODULE}: effect_ids: run_id and label must be non-empty")
        key = STABLE_RUN_MARK + effect_id_part(run_id) if run_key is None else run_key
        self._prefix = f"{call_effect_prefix(key)}{effect_id_part(label)}"
        self._count = itertools.count(1)

    def __next__(self) -> GeneratedEffectId:
        return GeneratedEffectId(f"{self._prefix}:{next(self._count)}")


__all__ = [
    "EffectIds",
    "GENERATION_SEPARATOR",
    "GLOBAL_EFFECT_PREFIX",
    "GeneratedEffectId",
    "RESERVED_EFFECT_PREFIXES",
    "RUN_EFFECT_PREFIX",
    "call_effect_prefix",
    "effect_id_part",
]
