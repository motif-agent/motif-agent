"""The only module that imports tystio-viewer, the optional extra 'viewer'."""

from tystio.agent.ext.extras import VIEWER_EXTRA, VIEWER_PACKAGE, viewer_is_missing
from tystio.agent.sdk.errors import install_hint

MODULE = "ext/viewer.py"

try:
    from tystio.viewer.analysis import (
        Certainty,
        FunctionNode,
        conditional_calls,
        definition_of,
        display_path,
        dotted_path,
        find_function,
        first_line_of,
        interface_of,
        is_local,
        resolve,
    )
    from tystio.viewer.loader import ReferenceLoadError, load_reference
    from tystio.viewer.schema import (
        AGENT_INPUT_FIELDS,
        MANIFEST_SCHEMA_VERSION,
        RUN_RESPONSE_FIELDS,
        UNRESOLVED_TARGET_PREFIX,
        Diagnostic,
        ManifestError,
        RunContractError,
        strengthen_edge,
        validate_run_request,
        validate_run_response,
    )
    from tystio.viewer.server import (
        LOOPBACK_NAMES,
        ManifestSource,
        RunCommand,
        make_server,
        viewer_url,
    )
except ModuleNotFoundError as missing:
    if not viewer_is_missing(missing):
        raise
    raise ModuleNotFoundError(
        f"{MODULE}: tystio-viewer: the manifest, analysis and viewer tools need it; "
        f"{install_hint(VIEWER_EXTRA)}",
        name=VIEWER_PACKAGE,
    ) from None

__all__ = [
    "AGENT_INPUT_FIELDS",
    "LOOPBACK_NAMES",
    "MANIFEST_SCHEMA_VERSION",
    "RUN_RESPONSE_FIELDS",
    "UNRESOLVED_TARGET_PREFIX",
    "Certainty",
    "Diagnostic",
    "FunctionNode",
    "ManifestError",
    "ManifestSource",
    "ReferenceLoadError",
    "RunCommand",
    "RunContractError",
    "conditional_calls",
    "definition_of",
    "display_path",
    "dotted_path",
    "find_function",
    "first_line_of",
    "interface_of",
    "is_local",
    "load_reference",
    "make_server",
    "resolve",
    "strengthen_edge",
    "validate_run_request",
    "validate_run_response",
    "viewer_url",
]
