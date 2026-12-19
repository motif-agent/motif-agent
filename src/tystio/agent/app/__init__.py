from importlib import import_module
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from tystio.agent.app.application import App
from tystio.agent.app.module import Module
from tystio.agent.app.pack import Pack
from tystio.agent.app.posture import PostureRefused, SigningKeys
from tystio.agent.sdk.profile import Profile

if TYPE_CHECKING:
    from tystio.agent._internal.runtime.policy.holder import PolicyHolder as PolicyHolder
    from tystio.agent.devtools.app import AgentApp as AgentApp
    from tystio.agent.ext.audit.asynchronous import AsyncJsonlAuditSink as AsyncJsonlAuditSink
    from tystio.agent.ext.audit.jsonl import JsonlAuditSink as JsonlAuditSink
    from tystio.agent.ext.storage.journal import FileEffectJournal as FileEffectJournal
    from tystio.agent.ext.storage.postgres import PostgresEffectJournal as PostgresEffectJournal
    from tystio.agent.ext.storage.runs import FileRunStore as FileRunStore
    from tystio.agent.ext.storage.state_log import FileStateLog as FileStateLog
    from tystio.agent.ext.trust.asymmetric import Ed25519Signer as Ed25519Signer
    from tystio.agent.ext.trust.asymmetric import Ed25519Verifier as Ed25519Verifier
    from tystio.agent.ext.trust.asymmetric import generate_private_key as generate_private_key
    from tystio.agent.ext.trust.asymmetric import private_key_from_pem as private_key_from_pem
    from tystio.agent.ext.trust.authoring import seal as seal
    from tystio.agent.kernel.permission import SHARED_TENANT as SHARED_TENANT
    from tystio.agent.kernel.permission import StaticDirectory as StaticDirectory
    from tystio.agent.kernel.permission_value import Permission as Permission
    from tystio.agent.kernel.policy.bundle import PolicyBundle as PolicyBundle
    from tystio.agent.kernel.policy.bundle import RiskTier as RiskTier
    from tystio.agent.kernel.policy.codec import decode_bundle as decode_bundle
    from tystio.agent.kernel.policy.codec import encode_bundle as encode_bundle
    from tystio.agent.kernel.policy.layers import PolicyLayer as PolicyLayer
    from tystio.agent.kernel.principal import PrincipalContext as PrincipalContext
    from tystio.agent.kernel.principal import PrincipalRef as PrincipalRef
    from tystio.agent.ports.state_log import StateMode as StateMode
    from tystio.agent.sdk.security.config import require_secure_posture as require_secure_posture

PRODUCTION_NAMES = MappingProxyType(
    {
        "AgentApp": "tystio.agent.devtools.app",
        "AsyncJsonlAuditSink": "tystio.agent.ext.audit.asynchronous",
        "Ed25519Signer": "tystio.agent.ext.trust.asymmetric",
        "Ed25519Verifier": "tystio.agent.ext.trust.asymmetric",
        "FileEffectJournal": "tystio.agent.ext.storage.journal",
        "FileRunStore": "tystio.agent.ext.storage.runs",
        "FileStateLog": "tystio.agent.ext.storage.state_log",
        "JsonlAuditSink": "tystio.agent.ext.audit.jsonl",
        "Permission": "tystio.agent.kernel.permission_value",
        "PolicyBundle": "tystio.agent.kernel.policy.bundle",
        "PolicyHolder": "tystio.agent._internal.runtime.policy.holder",
        "PolicyLayer": "tystio.agent.kernel.policy.layers",
        "PostgresEffectJournal": "tystio.agent.ext.storage.postgres",
        "PrincipalContext": "tystio.agent.kernel.principal",
        "PrincipalRef": "tystio.agent.kernel.principal",
        "RiskTier": "tystio.agent.kernel.policy.bundle",
        "SHARED_TENANT": "tystio.agent.kernel.permission",
        "StateMode": "tystio.agent.ports.state_log",
        "StaticDirectory": "tystio.agent.kernel.permission",
        "decode_bundle": "tystio.agent.kernel.policy.codec",
        "encode_bundle": "tystio.agent.kernel.policy.codec",
        "generate_private_key": "tystio.agent.ext.trust.asymmetric",
        "private_key_from_pem": "tystio.agent.ext.trust.asymmetric",
        "require_secure_posture": "tystio.agent.sdk.security.config",
        "seal": "tystio.agent.ext.trust.authoring",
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
        raise AttributeError(f"module 'tystio.agent.app' has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value
