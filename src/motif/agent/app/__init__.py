from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from motif.agent.app.application import App
from motif.agent.app.module import Module
from motif.agent.app.pack import Pack
from motif.agent.app.posture import PostureRefused, SigningKeys
from motif.agent.sdk.profile import Profile

if TYPE_CHECKING:
    from motif.agent._internal.runtime.policy.holder import PolicyHolder as PolicyHolder
    from motif.agent.devtools.app import AgentApp as AgentApp
    from motif.agent.ext.audit.asynchronous import AsyncJsonlAuditSink as AsyncJsonlAuditSink
    from motif.agent.ext.audit.jsonl import JsonlAuditSink as JsonlAuditSink
    from motif.agent.ext.storage.journal import FileEffectJournal as FileEffectJournal
    from motif.agent.ext.storage.postgres import PostgresEffectJournal as PostgresEffectJournal
    from motif.agent.ext.storage.runs import FileRunStore as FileRunStore
    from motif.agent.ext.storage.state_log import FileStateLog as FileStateLog
    from motif.agent.ext.trust.asymmetric import Ed25519Signer as Ed25519Signer
    from motif.agent.ext.trust.asymmetric import Ed25519Verifier as Ed25519Verifier
    from motif.agent.ext.trust.asymmetric import generate_private_key as generate_private_key
    from motif.agent.ext.trust.asymmetric import private_key_from_pem as private_key_from_pem
    from motif.agent.ext.trust.authoring import seal as seal
    from motif.agent.kernel.permission import SHARED_TENANT as SHARED_TENANT
    from motif.agent.kernel.permission import StaticDirectory as StaticDirectory
    from motif.agent.kernel.permission_value import Permission as Permission
    from motif.agent.kernel.policy.bundle import PolicyBundle as PolicyBundle
    from motif.agent.kernel.policy.bundle import RiskTier as RiskTier
    from motif.agent.kernel.policy.codec import decode_bundle as decode_bundle
    from motif.agent.kernel.policy.codec import encode_bundle as encode_bundle
    from motif.agent.kernel.policy.layers import PolicyLayer as PolicyLayer
    from motif.agent.kernel.principal import PrincipalContext as PrincipalContext
    from motif.agent.kernel.principal import PrincipalRef as PrincipalRef
    from motif.agent.ports.state_log import StateMode as StateMode
    from motif.agent.sdk.security.config import require_secure_posture as require_secure_posture

PRODUCTION_NAMES = MappingProxyType(
    {
        "AgentApp": "motif.agent.devtools.app",
        "AsyncJsonlAuditSink": "motif.agent.ext.audit.asynchronous",
        "Ed25519Signer": "motif.agent.ext.trust.asymmetric",
        "Ed25519Verifier": "motif.agent.ext.trust.asymmetric",
        "FileEffectJournal": "motif.agent.ext.storage.journal",
        "FileRunStore": "motif.agent.ext.storage.runs",
        "FileStateLog": "motif.agent.ext.storage.state_log",
        "JsonlAuditSink": "motif.agent.ext.audit.jsonl",
        "Permission": "motif.agent.kernel.permission_value",
        "PolicyBundle": "motif.agent.kernel.policy.bundle",
        "PolicyHolder": "motif.agent._internal.runtime.policy.holder",
        "PolicyLayer": "motif.agent.kernel.policy.layers",
        "PostgresEffectJournal": "motif.agent.ext.storage.postgres",
        "PrincipalContext": "motif.agent.kernel.principal",
        "PrincipalRef": "motif.agent.kernel.principal",
        "RiskTier": "motif.agent.kernel.policy.bundle",
        "SHARED_TENANT": "motif.agent.kernel.permission",
        "StateMode": "motif.agent.ports.state_log",
        "StaticDirectory": "motif.agent.kernel.permission",
        "decode_bundle": "motif.agent.kernel.policy.codec",
        "encode_bundle": "motif.agent.kernel.policy.codec",
        "generate_private_key": "motif.agent.ext.trust.asymmetric",
        "private_key_from_pem": "motif.agent.ext.trust.asymmetric",
        "require_secure_posture": "motif.agent.sdk.security.config",
        "seal": "motif.agent.ext.trust.authoring",
    }
)

__all__ = [
    "App",
    "Module",
    "Pack",
    "PostureRefused",
    "Profile",
    "SigningKeys",
    *sorted(PRODUCTION_NAMES),
]


def __getattr__(name: str) -> Any:
    module = PRODUCTION_NAMES.get(name)
    if module is None:
        raise AttributeError(f"module 'motif.agent.app' has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value
