"""The command line's viewer-backed parts, loaded only by the commands that need them."""

import motif.agent.ext.viewer  # noqa: F401 -- names the 'viewer' extra when it is missing
from motif.agent.devtools.manifest import build_manifest
from motif.viewer.schema import (
    RUN_RESPONSE_FIELDS,
    RunContractError,
    validate_run_request,
    validate_run_response,
)
from motif.viewer.server import (
    LOOPBACK_NAMES,
    ManifestSource,
    RunCommand,
    make_server,
    viewer_url,
)

__all__ = [
    "LOOPBACK_NAMES",
    "RUN_RESPONSE_FIELDS",
    "ManifestSource",
    "RunCommand",
    "RunContractError",
    "build_manifest",
    "make_server",
    "validate_run_request",
    "validate_run_response",
    "viewer_url",
]
