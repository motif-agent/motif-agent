"""Optional extras whose absence motif-agent names with the extra to install."""

VIEWER_EXTRA = "viewer"
VIEWER_PACKAGE = "motif.viewer"


def viewer_is_missing(missing: ModuleNotFoundError) -> bool:
    name = missing.name or ""
    return name == VIEWER_PACKAGE or name.startswith(f"{VIEWER_PACKAGE}.")


__all__ = ["VIEWER_EXTRA", "VIEWER_PACKAGE", "viewer_is_missing"]
