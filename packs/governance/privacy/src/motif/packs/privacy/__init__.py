"""Korean personal information retention: keep, may keep or destroy, with the articles."""

from motif.agent.app.pack import Pack
from motif.packs.privacy import _tools, retention, verifiers
from motif.packs.privacy.verifiers import RetentionVerifier

pack = Pack("privacy", group="governance", license="Apache-2.0")
pack.tool(name="retention.evaluate")(_tools.evaluate_retention)

__all__ = ["RetentionVerifier", "pack", "retention", "verifiers"]
