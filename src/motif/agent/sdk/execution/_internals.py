from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from motif.agent.sdk.execution.context import Context
    from motif.agent.sdk.execution.runtime import Runtime


def runtime_of(ctx: "Context") -> "Runtime":
    """The runtime that started the run of ``ctx``."""
    return ctx._runtime
