"""motif-viewer is the optional extra 'viewer'; importing this module names it when missing."""

import importlib.util

MODULE = "ext/viewer.py"
VIEWER_PACKAGE = "motif.viewer"
VIEWER_HINT = "pip install 'motif-agent[viewer]'"


def _installed() -> bool:
    try:
        return importlib.util.find_spec(VIEWER_PACKAGE) is not None
    except ModuleNotFoundError:
        return False


if not _installed():
    raise ModuleNotFoundError(
        f"{MODULE}: the manifest, analysis and viewer tools need motif-viewer; {VIEWER_HINT}",
        name=VIEWER_PACKAGE,
    )

__all__ = ["VIEWER_HINT", "VIEWER_PACKAGE"]
