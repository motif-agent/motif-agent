"""The standard blocks by role, with the module and name that define each; loads no block."""

MODULE = "blocks/standard.py"

SQL_PACKAGE = "motif.agent.blocks.sql"
STANDARD_BLOCKS: tuple[tuple[str, str, str], ...] = (
    ("answer", "motif.agent.blocks.answer", "answer"),
    ("batch.classify", "motif.agent.blocks.batch", "classify"),
    ("calculate", "motif.agent.blocks.calculate", "calculate"),
    ("chunk", "motif.agent.blocks.chunk", "chunk"),
    ("clarify", "motif.agent.blocks.clarify", "clarify"),
    ("classify", "motif.agent.blocks.classify", "classify"),
    ("context.pack", "motif.agent.blocks.context", "pack"),
    ("date.resolve", "motif.agent.blocks.date", "resolve"),
    ("document.parse", "motif.agent.blocks.document", "parse"),
    ("entity.link", "motif.agent.blocks.entity", "link"),
    ("extract", "motif.agent.blocks.extract", "extract"),
    ("generate", "motif.agent.blocks.generate", "generate"),
    ("guardrail", "motif.agent.blocks.guardrail", "guardrail"),
    ("normalize", "motif.agent.blocks.normalize", "normalize"),
    ("output.generate", "motif.agent.blocks.output", "generate"),
    ("pii.mask", "motif.agent.blocks.pii", "mask"),
    ("ranking.merge", "motif.agent.blocks.ranking", "merge"),
    ("reconcile", "motif.agent.blocks.reconcile", "reconcile"),
    ("rerank", "motif.agent.blocks.rerank", "rerank"),
    ("retrieve", "motif.agent.blocks.retrieve", "retrieve"),
    ("route", "motif.agent.blocks.route", "route"),
    ("state.track", "motif.agent.blocks.state", "track"),
    ("template.render", "motif.agent.blocks.template", "render"),
    ("tool.dispatch", "motif.agent.blocks.tool", "dispatch"),
    ("sql.generate", SQL_PACKAGE, "generate"),
    ("sql.query", SQL_PACKAGE, "query"),
)


def standard_names() -> tuple[str, ...]:
    """Every standard block's role, the SQL blocks included even without sqlglot."""
    return tuple(role for role, _, _ in STANDARD_BLOCKS)


__all__ = ["SQL_PACKAGE", "STANDARD_BLOCKS", "standard_names"]
