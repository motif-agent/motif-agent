"""The privacy pack: its Pack and tools."""

from motif.agent.app.pack import Pack
from motif.packs.privacy import _tools

pack = Pack("privacy", group="governance", license="Apache-2.0")
pack.tool(name="retention.evaluate")(_tools.evaluate_retention)
