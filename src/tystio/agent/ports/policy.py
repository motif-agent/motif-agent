from typing import Protocol

MODULE = "ports/policy.py"


class PolicyVersionSink(Protocol):
    """Optional: add_execution_guard(guard) also runs the holder's guard; the kernel has it."""

    def set_policy_version(self, policy_version: str) -> None: ...


__all__ = ["PolicyVersionSink"]
