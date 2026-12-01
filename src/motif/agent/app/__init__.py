"""Assemble an agent application: ``App``, ``Module``, and what a SECURE deployment needs.

Everything a production (SECURE) setup uses can be imported from here, so an application
never has to import from ``motif.agent.core`` or ``motif.agent.ext`` directly. Names that
need an optional dependency load on first use and say which extra to install when it is
missing: the Ed25519 helpers need ``motif-agent[asymmetric]`` and ``PostgresEffectJournal``
needs ``motif-agent[postgres]``.
"""

from importlib import import_module
from typing import TYPE_CHECKING, Any

from motif.agent.app.application import App
from motif.agent.app.module import Module
from motif.agent.app.posture import PostureRefused, SigningKeys

if TYPE_CHECKING:
    from motif.agent.core.mediation.permission import SHARED_TENANT as SHARED_TENANT
    from motif.agent.core.mediation.permission import StaticDirectory as StaticDirectory
    from motif.agent.core.mediation.permission_value import Permission as Permission
    from motif.agent.core.mediation.principal import PrincipalContext as PrincipalContext
    from motif.agent.core.mediation.principal import PrincipalRef as PrincipalRef
    from motif.agent.core.policy.bundle import PolicyBundle as PolicyBundle
    from motif.agent.core.policy.bundle import PolicyHolder as PolicyHolder
    from motif.agent.core.policy.bundle import RiskTier as RiskTier
    from motif.agent.core.policy.genesis import StateMode as StateMode
    from motif.agent.core.policy.layers import PolicyLayer as PolicyLayer
    from motif.agent.ext.audit.asynchronous import AsyncJsonlAuditSink as AsyncJsonlAuditSink
    from motif.agent.ext.audit.jsonl import JsonlAuditSink as JsonlAuditSink
    from motif.agent.ext.storage.persistence import FileEffectJournal as FileEffectJournal
    from motif.agent.ext.storage.postgres import PostgresEffectJournal as PostgresEffectJournal
    from motif.agent.ext.storage.state_log import FileStateLog as FileStateLog
    from motif.agent.ext.trust.asymmetric import Ed25519Signer as Ed25519Signer
    from motif.agent.ext.trust.asymmetric import Ed25519Verifier as Ed25519Verifier
    from motif.agent.ext.trust.asymmetric import generate_private_key as generate_private_key
    from motif.agent.ext.trust.asymmetric import private_key_from_pem as private_key_from_pem
    from motif.agent.ext.trust.authoring import seal as seal
    from motif.agent.sdk.security.config import require_secure_posture as require_secure_posture

PRODUCTION_NAMES = {
    "AsyncJsonlAuditSink": "motif.agent.ext.audit.asynchronous",
    "Ed25519Signer": "motif.agent.ext.trust.asymmetric",
    "Ed25519Verifier": "motif.agent.ext.trust.asymmetric",
    "FileEffectJournal": "motif.agent.ext.storage.persistence",
    "FileStateLog": "motif.agent.ext.storage.state_log",
    "JsonlAuditSink": "motif.agent.ext.audit.jsonl",
    "Permission": "motif.agent.core.mediation.permission_value",
    "PolicyBundle": "motif.agent.core.policy.bundle",
    "PolicyHolder": "motif.agent.core.policy.bundle",
    "PolicyLayer": "motif.agent.core.policy.layers",
    "PostgresEffectJournal": "motif.agent.ext.storage.postgres",
    "PrincipalContext": "motif.agent.core.mediation.principal",
    "PrincipalRef": "motif.agent.core.mediation.principal",
    "RiskTier": "motif.agent.core.policy.bundle",
    "SHARED_TENANT": "motif.agent.core.mediation.permission",
    "StateMode": "motif.agent.core.policy.genesis",
    "StaticDirectory": "motif.agent.core.mediation.permission",
    "generate_private_key": "motif.agent.ext.trust.asymmetric",
    "private_key_from_pem": "motif.agent.ext.trust.asymmetric",
    "require_secure_posture": "motif.agent.sdk.security.config",
    "seal": "motif.agent.ext.trust.authoring",
}

__all__ = ["App", "Module", "PostureRefused", "SigningKeys", *sorted(PRODUCTION_NAMES)]


def __getattr__(name: str) -> Any:
    module = PRODUCTION_NAMES.get(name)
    if module is None:
        raise AttributeError(f"module 'motif.agent.app' has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value
