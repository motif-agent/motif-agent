"""Korean personal data retention with its articles: a decision aid, not legal advice."""

from tystio.agent.app.pack import Pack
from tystio.packs.privacy import _tools, retention, verifiers
from tystio.packs.privacy.verifiers import RetentionVerifier

pack = Pack("privacy", group="governance", license="Apache-2.0")
pack.tool(name="retention.evaluate", key_scope="call")(_tools.evaluate_retention)

__all__ = ["RetentionVerifier", "pack", "retention", "verifiers"]
