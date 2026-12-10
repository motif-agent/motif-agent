from collections.abc import Callable

from hypothesis import settings
from hypothesis.stateful import RuleBasedStateMachine, run_state_machine_as_test


def examples(count: int, *, steps: int = 50) -> settings:
    """Reproducible settings: ``count`` fixed examples of at most ``steps`` rules, no files."""
    return settings(
        max_examples=count,
        stateful_step_count=steps,
        derandomize=True,
        database=None,
        deadline=None,
    )


def run_machine(factory: Callable[[], RuleBasedStateMachine], count: int, *, steps: int) -> None:
    """Run the state machine ``factory`` builds for ``count`` examples of ``steps`` rules."""
    run_state_machine_as_test(factory, settings=examples(count, steps=steps))  # type: ignore[arg-type]
