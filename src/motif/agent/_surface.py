"""Which modules are a supported contract: Public, Extension, or (everything else) Internal."""

# Why: Public modules are what an application imports; Extension modules hold the protocols
# an outside implementation (journal, audit sink, directory, verifier, transport) is written
# against. Any other module is Internal: importable, but its names may change in any release.
# The public surface snapshot fixes only Public and Extension modules, and packs import the
# core only through them.

# Why: every module directly under these packages is Public, and so is the package itself.
PUBLIC_PACKAGES = frozenset(
    {
        "motif.agent.blocks",
        "motif.agent.contracts",
        "motif.agent.recipes",
    }
)

PUBLIC = frozenset(
    {
        "motif.agent.app",
        "motif.agent.app.pack",
        "motif.agent.sdk",
        "motif.agent.sdk.errors",
        "motif.agent.sdk.profile",
        "motif.agent.sdk.testing",
        "motif.agent.bridge.anthropic",
        "motif.agent.bridge.bedrock_boto",
        "motif.agent.bridge.claude_agent",
        "motif.agent.bridge.cohere",
        "motif.agent.bridge.gemini",
        "motif.agent.bridge.http",
        "motif.agent.bridge.mistral",
        "motif.agent.bridge.ollama",
        "motif.agent.bridge.openai_agents",
        "motif.agent.bridge.proxy",
        "motif.agent.bridge.pydantic_ai",
        "motif.agent.bridge.tools",
        "motif.agent.ext.audit.asynchronous",
        "motif.agent.ext.audit.jsonl",
        "motif.agent.ext.audit.outbox",
        "motif.agent.ext.audit.sqlite",
        "motif.agent.ext.integrations.fastapi",
        "motif.agent.ext.integrations.langchain",
        "motif.agent.ext.integrations.mcp",
        "motif.agent.ext.integrations.otel",
        "motif.agent.ext.integrations.providers.openai",
        "motif.agent.ext.redaction",
        "motif.agent.ext.replay.guard",
        "motif.agent.ext.replay.recording",
        "motif.agent.ext.storage.anchor",
        "motif.agent.ext.storage.errors",
        "motif.agent.ext.storage.journal",
        "motif.agent.ext.storage.ledger",
        "motif.agent.ext.storage.postgres",
        "motif.agent.ext.storage.records",
        "motif.agent.ext.storage.runs",
        "motif.agent.ext.storage.state_log",
        "motif.agent.ext.trust.asymmetric",
        "motif.agent.ext.trust.authoring",
        "motif.agent.ext.trust.human_review",
    }
)

EXTENSION = frozenset(
    {
        "motif.agent.bridge.contract",
        "motif.agent.bridge.ruleset",
        "motif.agent.bridge.ruleset_json",
        "motif.agent.bridge.transport",
        "motif.agent.bridge.transport_httpx",
        "motif.agent.core.assurance.evidence",
        "motif.agent.core.assurance.receipt",
        "motif.agent.core.audit",
        "motif.agent.core.effects.errors",
        "motif.agent.core.effects.journal",
        "motif.agent.core.effects.state",
        "motif.agent.core.mediation.kernel",
        "motif.agent.core.mediation.permission",
        "motif.agent.core.mediation.permission_value",
        "motif.agent.core.mediation.principal",
        "motif.agent.core.policy.bundle",
        "motif.agent.core.policy.holder",
        "motif.agent.core.runs.clock",
        "motif.agent.core.signing",
        "motif.agent.sdk.security.config",
        "motif.agent.sdk.security.release_basis",
        "motif.agent.sdk.security.signing",
    }
)


def tier_of(module: str) -> str:
    """'public', 'extension' or 'internal' for a dotted module name under motif.agent."""
    if module in PUBLIC or module in PUBLIC_PACKAGES:
        return "public"
    parent = module.rpartition(".")[0]
    if parent in PUBLIC_PACKAGES:
        return "public"
    if module in EXTENSION:
        return "extension"
    return "internal"


def supported(module: str) -> bool:
    """Whether the module is a Public or Extension contract."""
    return tier_of(module) != "internal"
