from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from motif.agent.core.assurance.receipt import Receipt
    from motif.agent.sdk.execution.context import Context
    from motif.agent.sdk.execution.runtime import Runtime
    from motif.agent.sdk.execution.scopes import InvocationScope, RunScope


def runtime_of(ctx: "Context") -> "Runtime":
    """The runtime that started the run of ``ctx``."""
    return ctx._runtime


def run_scope_of(ctx: "Context") -> "RunScope":
    """The run-owned state every context derived in this run shares."""
    return ctx._run


def invocation_of(ctx: "Context") -> "InvocationScope":
    """The state of the agent call ``ctx`` runs in."""
    return ctx._invocation


def decides_in_call(ctx: "Context") -> bool:
    """Whether release decisions of ``ctx`` belong to its agent call rather than to the run."""
    return ctx._isolated


def receipts_of(ctx: "Context") -> "list[Receipt]":
    """The receipts ``ctx`` issued or inherited from its caller, newest last."""
    return ctx._receipts


def agent_node_of(ctx: "Context") -> str | None:
    """The node id of the agent ``ctx`` runs for, which picks its policy scope."""
    return ctx._agent_node_id
