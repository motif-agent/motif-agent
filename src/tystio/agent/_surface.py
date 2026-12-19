"""Which modules are a supported contract: Public, Extension, or (everything else) Internal."""

# Why: Public modules are what an application imports; Extension modules hold the protocols
# an outside implementation (journal, audit sink, directory, verifier, transport) is written
# against. Any other module is Internal: importable, but its names may change in any release.
# The public surface snapshot fixes only Public and Extension modules, and packs import the
# core only through them.

# Why: every module directly under these packages is Public, and so is the package itself.
PUBLIC_PACKAGES = frozenset(
    {
        "tystio.agent.blocks",
        "tystio.agent.contracts",
        "tystio.agent.recipes",
    }
)

PUBLIC = frozenset(
    {
        "tystio.agent",
        "tystio.agent.app",
        "tystio.agent.app.pack",
        "tystio.agent.sdk",
        "tystio.agent.sdk.errors",
        "tystio.agent.sdk.profile",
        "tystio.agent.sdk.testing",
        "tystio.agent.bridge.anthropic",
        "tystio.agent.bridge.bedrock_boto",
        "tystio.agent.bridge.claude_agent",
        "tystio.agent.bridge.cohere",
        "tystio.agent.bridge.gemini",
        "tystio.agent.bridge.http",
        "tystio.agent.bridge.mistral",
        "tystio.agent.bridge.ollama",
        "tystio.agent.bridge.openai_agents",
        "tystio.agent.bridge.proxy",
        "tystio.agent.bridge.pydantic_ai",
        "tystio.agent.bridge.tools",
        "tystio.agent.ext.audit.asynchronous",
        "tystio.agent.ext.audit.jsonl",
        "tystio.agent.ext.audit.outbox",
        "tystio.agent.ext.audit.sqlite",
        "tystio.agent.ext.integrations.fastapi",
        "tystio.agent.ext.integrations.langchain",
        "tystio.agent.ext.integrations.mcp",
        "tystio.agent.ext.integrations.otel",
        "tystio.agent.ext.integrations.providers.openai",
        "tystio.agent.ext.redaction",
        "tystio.agent.ext.replay.guard",
        "tystio.agent.ext.replay.recording",
        "tystio.agent.ext.storage.anchor",
        "tystio.agent.ext.storage.errors",
        "tystio.agent.ext.storage.journal",
        "tystio.agent.ext.storage.ledger",
        "tystio.agent.ext.storage.postgres",
        "tystio.agent.ext.storage.records",
        "tystio.agent.ext.storage.runs",
        "tystio.agent.ext.storage.state_log",
        "tystio.agent.ext.trust.asymmetric",
        "tystio.agent.ext.trust.authoring",
        "tystio.agent.ext.trust.human_review",
    }
)

EXTENSION = frozenset(
    {
        "tystio.agent.bridge.contract",
        "tystio.agent.bridge.ruleset",
        "tystio.agent.bridge.ruleset_json",
        "tystio.agent.bridge.transport",
        "tystio.agent.bridge.transport_httpx",
        "tystio.agent.kernel.audit",
        "tystio.agent.kernel.clock",
        "tystio.agent.kernel.effects.errors",
        "tystio.agent.kernel.effects.state",
        "tystio.agent.kernel.evidence",
        "tystio.agent.kernel.operation",
        "tystio.agent.kernel.permission",
        "tystio.agent.kernel.permission_value",
        "tystio.agent.kernel.policy.bundle",
        "tystio.agent.kernel.policy.view",
        "tystio.agent.kernel.principal",
        "tystio.agent.kernel.receipts",
        "tystio.agent.kernel.signing",
        "tystio.agent.ports.audit",
        "tystio.agent.ports.journal",
        "tystio.agent.ports.policy",
        "tystio.agent.ports.state_log",
        "tystio.agent.ports.verification",
        "tystio.agent.sdk.security.config",
        "tystio.agent.sdk.security.release_basis",
    }
)


def tier_of(module: str) -> str:
    """'public', 'extension' or 'internal' for a dotted module name under tystio.agent."""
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
