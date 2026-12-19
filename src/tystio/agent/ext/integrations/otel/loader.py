from types import ModuleType

from tystio.agent.sdk.errors import install_hint

MODULE = "ext/integrations/otel/loader.py"

INSTALL_HINT = install_hint("otel")
FILE_INSTALL_HINT = install_hint("otel-file")


class OtelUnavailable(Exception):
    def __init__(self, package: str = "opentelemetry", hint: str = INSTALL_HINT) -> None:
        super().__init__(f"{MODULE}: {package}: package is not installed; {hint}")


def load_api() -> tuple[ModuleType, ModuleType]:
    """The metrics and trace APIs, imported late so the otel modules import without the extra."""
    try:
        from opentelemetry import metrics, trace
    except ImportError as error:
        raise OtelUnavailable() from error
    return metrics, trace


def load_sdk() -> tuple[ModuleType, ModuleType]:
    """The SDK trace and export modules, imported late as only the otel-file extra has them."""
    try:
        from opentelemetry.sdk import trace
        from opentelemetry.sdk.trace import export
    except ImportError as error:
        raise OtelUnavailable("opentelemetry-sdk", FILE_INSTALL_HINT) from error
    return trace, export


__all__ = ["FILE_INSTALL_HINT", "INSTALL_HINT", "OtelUnavailable", "load_api", "load_sdk"]
