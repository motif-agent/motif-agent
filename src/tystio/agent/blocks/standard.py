"""The standard blocks by role, with the module and name that define each; loads no block."""

MODULE = "blocks/standard.py"

SQL_PACKAGE = "tystio.agent.blocks.sql"
STANDARD_BLOCKS: tuple[tuple[str, str, str], ...] = (
    ("answer", "tystio.agent.blocks.answer", "answer"),
    ("batch.classify", "tystio.agent.blocks.batch", "classify"),
    ("calculate", "tystio.agent.blocks.calculate", "calculate"),
    ("chunk", "tystio.agent.blocks.chunk", "chunk"),
    ("clarify", "tystio.agent.blocks.clarify", "clarify"),
    ("classify", "tystio.agent.blocks.classify", "classify"),
    ("context.pack", "tystio.agent.blocks.context", "pack"),
    ("date.resolve", "tystio.agent.blocks.date", "resolve"),
    ("document.parse", "tystio.agent.blocks.document", "parse"),
    ("entity.link", "tystio.agent.blocks.entity", "link"),
    ("extract", "tystio.agent.blocks.extract", "extract"),
    ("generate", "tystio.agent.blocks.generate", "generate"),
    ("guardrail", "tystio.agent.blocks.guardrail", "guardrail"),
    ("normalize", "tystio.agent.blocks.normalize", "normalize"),
    ("output.generate", "tystio.agent.blocks.output", "generate"),
    ("pii.mask", "tystio.agent.blocks.pii", "mask"),
    ("ranking.merge", "tystio.agent.blocks.ranking", "merge"),
    ("reconcile", "tystio.agent.blocks.reconcile", "reconcile"),
    ("rerank", "tystio.agent.blocks.rerank", "rerank"),
    ("retrieve", "tystio.agent.blocks.retrieve", "retrieve"),
    ("route", "tystio.agent.blocks.route", "route"),
    ("state.track", "tystio.agent.blocks.state", "track"),
    ("template.render", "tystio.agent.blocks.template", "render"),
    ("tool.dispatch", "tystio.agent.blocks.tool", "dispatch"),
    ("sql.generate", SQL_PACKAGE, "generate"),
    ("sql.query", SQL_PACKAGE, "query"),
)


def standard_names() -> tuple[str, ...]:
    """Every standard block's role, the SQL blocks included even without sqlglot."""
    return tuple(role for role, _, _ in STANDARD_BLOCKS)


__all__ = ["SQL_PACKAGE", "STANDARD_BLOCKS", "standard_names"]
