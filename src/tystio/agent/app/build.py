import dataclasses
import inspect
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

from tystio.agent.app.posture import AppSettings, PostureRefused
from tystio.agent.app.trace import with_trace
from tystio.agent.kernel.operation import Adapter, Route
from tystio.agent.kernel.policy.layers import PolicyLayer
from tystio.agent.platform.clock import wall_clock
from tystio.agent.ports.verification import Verifier
from tystio.agent.sdk.agents.nodes import node_spec_of
from tystio.agent.sdk.errors import SdkError, SdkWarning
from tystio.agent.sdk.execution.adapters import JsonFunction
from tystio.agent.sdk.execution.development import (
    DEVELOPMENT_LAYER,
    declared_registry,
    development_adapters,
)
from tystio.agent.sdk.execution.runtime import Runtime
from tystio.agent.sdk.release.gate import GateMode
from tystio.agent.sdk.security.config import SecurityConfig
from tystio.agent.sdk.security.validation import validate_settings

DEVELOPMENT_POLICY_SCOPE = "agent"
SECURE_POLICY_SCOPE = "union"
RESERVED_OPTIONS = frozenset(
    {
        "verifiers",
        "policy_layers",
        "security",
        "registered",
        "agents",
        "journal",
        "audit",
        "providers",
    }
)
RESERVED_SECURITY = frozenset(
    {
        "posture",
        "policy_holder",
        "principal_directory",
        "receipt_signer",
        "receipt_verifier",
    }
)

MODULE = "app/build.py"


@dataclass(frozen=True)
class AppParts:
    tools: Sequence[Any]
    checks: Sequence[Verifier]
    agents: Sequence[Callable[..., Any]]
    blocks: Sequence[Callable[..., Any]]
    models: Mapping[str, JsonFunction]
    providers: Sequence[Any]


def _checked_options(options: Mapping[str, Any]) -> dict[str, Any]:
    allowed = set(inspect.signature(Runtime.local).parameters) - RESERVED_OPTIONS
    reserved = sorted(set(options) & RESERVED_OPTIONS)
    if reserved:
        raise SdkError(
            f"{MODULE}: runtime_options: {reserved} are set by the App; use its own arguments"
        )
    unknown = sorted(set(options) - allowed)
    if unknown:
        raise SdkError(
            f"{MODULE}: runtime_options: {unknown} are not Runtime.local options; "
            f"available: {sorted(allowed)}"
        )
    return dict(options)


def _checked_security(options: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {f.name for f in dataclasses.fields(SecurityConfig)} - RESERVED_SECURITY
    unknown = sorted(set(options) - allowed)
    if unknown:
        raise SdkError(
            f"{MODULE}: security_options: {unknown} are not settable here; "
            f"available: {sorted(allowed)}"
        )
    return dict(options)


def _adapters(parts: AppParts, extra: Mapping[Route, Adapter] | None) -> dict[Route, Adapter]:
    return development_adapters(parts.models, (), extra or {})


def _warn_unrequired(parts: AppParts, demanded: set[str]) -> None:
    for agent in parts.agents:
        spec = node_spec_of(agent)
        if spec is not None:
            demanded.update(spec.requires)
    for block in parts.blocks:
        spec = node_spec_of(block)
        if spec is not None:
            demanded.update(spec.grants)
    for check in parts.checks:
        if check.dimension_id not in demanded:
            warnings.warn(
                f"{MODULE}: development: check '{check.verifier_id}' "
                f"(dimension '{check.dimension_id}') is never required, so release will not "
                "run it; declare it with @app.agent(requires=[...]) or "
                "App.development(require=[...])",
                SdkWarning,
                stacklevel=4,
            )


def _simulates_latency(options: Mapping[str, Any]) -> bool:
    faults = options.get("faults")
    return (
        options.get("fidelity") == "remote" and faults is not None and faults.latency > timedelta(0)
    )


def build_development(settings: AppSettings, parts: AppParts) -> Runtime:
    options = with_trace(_checked_options(settings.runtime_options), settings.trace)
    required = settings.require
    revisable = settings.revisable
    _warn_unrequired(parts, set(required | revisable))
    security = SecurityConfig.development()
    if settings.mode is GateMode.REPORT:
        security = replace(security, allow_unenforced_release=True)
    layer = PolicyLayer(
        DEVELOPMENT_LAYER,
        required_dimensions=required,
        revisable_dimensions=revisable or None,
    )
    adapters = _adapters(parts, options.pop("adapters", None))
    registry = options.pop("registry", None) or declared_registry(
        parts.agents, parts.checks, required | revisable
    )
    options.setdefault("policy_scope", DEVELOPMENT_POLICY_SCOPE)
    if options.get("clock") is None and not _simulates_latency(options):
        options["clock"] = wall_clock
    return Runtime.local(
        registry=registry,
        verifiers=parts.checks,
        policy_layers=[layer],
        security=security,
        adapters=adapters,
        journal=settings.journal,
        audit=settings.audit,
        agents=parts.agents,
        registered=parts.tools,
        providers=parts.providers,
        **options,
    )


def _secure_config(settings: AppSettings) -> SecurityConfig:
    keys = settings.keys
    if keys is None:
        raise PostureRefused(f"{MODULE}: keys: the secure posture needs signing keys")
    extra = _checked_security(settings.security_options)
    return SecurityConfig(
        policy_holder=settings.policy,
        principal_directory=settings.principals,
        **keys.security_fields(),
        **extra,
    )


def build_secure(settings: AppSettings, parts: AppParts) -> Runtime:
    options = with_trace(_checked_options(settings.runtime_options), settings.trace)
    adapters = _adapters(parts, options.pop("adapters", None))
    registry = options.pop("registry", None) or declared_registry(parts.agents, parts.checks)
    options.setdefault("policy_scope", SECURE_POLICY_SCOPE)
    return Runtime.local(
        registry=registry,
        verifiers=parts.checks,
        security=_secure_config(settings),
        adapters=adapters,
        journal=settings.journal,
        audit=settings.audit,
        agents=parts.agents,
        registered=parts.tools,
        providers=parts.providers,
        **options,
    )


def check_settings(settings: AppSettings) -> None:
    """Refuse what the settings alone decide when the App is built, not at its first run."""
    _checked_options(settings.runtime_options)
    if settings.development:
        validate_settings(SecurityConfig.development(), journal=settings.journal)
    else:
        validate_settings(_secure_config(settings), journal=settings.journal)


def build_runtime(settings: AppSettings, parts: AppParts) -> Runtime:
    if settings.development:
        return build_development(settings, parts)
    return build_secure(settings, parts)
