import inspect
import warnings
from collections.abc import Callable
from typing import Any

from motif.agent.sdk.errors import VerifierSignatureError

PLAIN_ARITY = 2
MEDIATED_ARITY = 3


def _name(function: Any) -> str:
    return str(getattr(function, "__name__", repr(function)))


def _positional_count(function: Callable[..., Any]) -> tuple[int, bool]:
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError) as error:
        raise VerifierSignatureError(
            f"sdk/agents/verifier_shape.py: verifier: '{_name(function)}': signature is not "
            "inspectable"
        ) from error
    positional = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    count = sum(1 for p in parameters if p.kind in positional)
    variadic = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in parameters)
    return count, variadic


def is_mediated(function: Callable[..., Any], declared: bool | None) -> bool:
    count, variadic = _positional_count(function)
    name = _name(function)
    if declared is not None:
        expected = MEDIATED_ARITY if declared else PLAIN_ARITY
        if count != expected and not (variadic and count < expected):
            shape = "(calls, subject, evidence)" if declared else "(subject, evidence)"
            raise VerifierSignatureError(
                f"sdk/agents/verifier_shape.py: verifier: '{name}' declared mediated={declared} "
                f"must take {shape}, found {count} positional parameters"
            )
        return declared
    if variadic or count not in (PLAIN_ARITY, MEDIATED_ARITY):
        raise VerifierSignatureError(
            f"sdk/agents/verifier_shape.py: verifier: '{name}' has an ambiguous signature; "
            "take (subject, evidence) or (calls, subject, evidence) and set mediated"
        )
    if count == MEDIATED_ARITY:
        warnings.warn(
            f"sdk/agents/verifier_shape.py: verifier: '{name}' takes three parameters; "
            "pass mediated=True explicitly",
            DeprecationWarning,
            stacklevel=4,
        )
        return True
    return False
