"""The core names a pack may import; each loads its module on first use."""

from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.agent.app.pack import Pack as Pack
    from motif.agent.blocks.date import rules as date_rules
    from motif.agent.blocks.document import MAX_PAGE_CHARS as MAX_PAGE_CHARS
    from motif.agent.blocks.document import MAX_PAGES as MAX_PAGES
    from motif.agent.blocks.document import ParseRequest as ParseRequest
    from motif.agent.blocks.document import ParserProvider as ParserProvider
    from motif.agent.blocks.document import Parsing as Parsing
    from motif.agent.blocks.normalize import STEPS as STANDARD_STEPS
    from motif.agent.blocks.normalize import NormalizeStep as NormalizeStep
    from motif.agent.blocks.normalize import steps as normalize_steps
    from motif.agent.blocks.pii import DEFAULT_PATTERNS as DEFAULT_PII_PATTERNS
    from motif.agent.blocks.pii import Patterns as PiiPatterns
    from motif.agent.blocks.pii import patterns as pii_patterns
    from motif.agent.bridge.http import client as http_client
    from motif.agent.bridge.transport import CredentialTransport as CredentialTransport
    from motif.agent.bridge.transport import EnvironmentTransport as EnvironmentTransport
    from motif.agent.bridge.transport import ResponseTooLarge as ResponseTooLarge
    from motif.agent.bridge.transport import UpstreamError as UpstreamError
    from motif.agent.contracts import Money as Money
    from motif.agent.contracts import ParsedNumber as ParsedNumber
    from motif.agent.contracts import ParsedPeriod as ParsedPeriod
    from motif.agent.contracts import ParsedQuantity as ParsedQuantity
    from motif.agent.contracts import Validation as Validation
    from motif.agent.core.checks import is_count as is_count
    from motif.agent.core.checks import require_count as require_count
    from motif.agent.core.checks import require_flag as require_flag
    from motif.agent.core.digest import strict_json as strict_json
    from motif.agent.core.values import json_object as json_object
    from motif.agent.core.values import json_value as json_value
    from motif.agent.sdk import Context as Context
    from motif.agent.sdk import Diagnostic as Diagnostic
    from motif.agent.sdk import Snapshot as Snapshot
    from motif.agent.sdk import Verdict as Verdict
    from motif.agent.sdk import VerificationCalls as VerificationCalls
    from motif.agent.sdk import VerificationResult as VerificationResult
    from motif.agent.sdk.errors import install_hint as install_hint
    from motif.agent.sdk.profile import Profile as Profile

SOURCES = MappingProxyType(
    {
        "CredentialTransport": ("motif.agent.bridge.transport", "CredentialTransport"),
        "Context": ("motif.agent.sdk", "Context"),
        "DEFAULT_PII_PATTERNS": ("motif.agent.blocks.pii", "DEFAULT_PATTERNS"),
        "Diagnostic": ("motif.agent.sdk", "Diagnostic"),
        "EnvironmentTransport": ("motif.agent.bridge.transport", "EnvironmentTransport"),
        "MAX_PAGES": ("motif.agent.blocks.document", "MAX_PAGES"),
        "MAX_PAGE_CHARS": ("motif.agent.blocks.document", "MAX_PAGE_CHARS"),
        "Money": ("motif.agent.contracts", "Money"),
        "NormalizeStep": ("motif.agent.blocks.normalize", "NormalizeStep"),
        "Pack": ("motif.agent.app.pack", "Pack"),
        "ParseRequest": ("motif.agent.blocks.document", "ParseRequest"),
        "ParsedNumber": ("motif.agent.contracts", "ParsedNumber"),
        "ParsedPeriod": ("motif.agent.contracts", "ParsedPeriod"),
        "ParsedQuantity": ("motif.agent.contracts", "ParsedQuantity"),
        "ParserProvider": ("motif.agent.blocks.document", "ParserProvider"),
        "Parsing": ("motif.agent.blocks.document", "Parsing"),
        "PiiPatterns": ("motif.agent.blocks.pii", "Patterns"),
        "Profile": ("motif.agent.sdk.profile", "Profile"),
        "ResponseTooLarge": ("motif.agent.bridge.transport", "ResponseTooLarge"),
        "STANDARD_STEPS": ("motif.agent.blocks.normalize", "STEPS"),
        "Snapshot": ("motif.agent.sdk", "Snapshot"),
        "UpstreamError": ("motif.agent.bridge.transport", "UpstreamError"),
        "Validation": ("motif.agent.contracts", "Validation"),
        "Verdict": ("motif.agent.sdk", "Verdict"),
        "VerificationCalls": ("motif.agent.sdk", "VerificationCalls"),
        "VerificationResult": ("motif.agent.sdk", "VerificationResult"),
        "date_rules": ("motif.agent.blocks.date", "rules"),
        "http_client": ("motif.agent.bridge.http", "client"),
        "install_hint": ("motif.agent.sdk.errors", "install_hint"),
        "is_count": ("motif.agent.core.checks", "is_count"),
        "json_object": ("motif.agent.core.values", "json_object"),
        "json_value": ("motif.agent.core.values", "json_value"),
        "normalize_steps": ("motif.agent.blocks.normalize", "steps"),
        "pii_patterns": ("motif.agent.blocks.pii", "patterns"),
        "require_count": ("motif.agent.core.checks", "require_count"),
        "require_flag": ("motif.agent.core.checks", "require_flag"),
        "strict_json": ("motif.agent.core.digest", "strict_json"),
    }
)

__all__ = [
    "Context",
    "CredentialTransport",
    "DEFAULT_PII_PATTERNS",
    "Diagnostic",
    "EnvironmentTransport",
    "MAX_PAGES",
    "MAX_PAGE_CHARS",
    "Money",
    "NormalizeStep",
    "Pack",
    "ParseRequest",
    "ParsedNumber",
    "ParsedPeriod",
    "ParsedQuantity",
    "ParserProvider",
    "Parsing",
    "PiiPatterns",
    "Profile",
    "ResponseTooLarge",
    "STANDARD_STEPS",
    "Snapshot",
    "UpstreamError",
    "Validation",
    "Verdict",
    "VerificationCalls",
    "VerificationResult",
    "date_rules",
    "http_client",
    "install_hint",
    "is_count",
    "json_object",
    "json_value",
    "normalize_steps",
    "pii_patterns",
    "require_count",
    "require_flag",
    "strict_json",
]


def __getattr__(name: str) -> Any:
    source = SOURCES.get(name)
    if source is None:
        raise AttributeError(f"module 'motif.agent.packkit' has no attribute {name!r}")
    module, attribute = source
    value = getattr(import_module(module), attribute)
    globals()[name] = value
    return value
