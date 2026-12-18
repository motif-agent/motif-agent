from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast

import pytest

from motif.agent._internal.runtime.state_log import StateMode
from motif.agent.adapters.journal.memory import InMemoryJournal
from motif.agent.kernel.operation import OperationKind
from motif.agent.kernel.policy.layers import PolicyLayer
from motif.agent.kernel.signing import HmacVerifier
from motif.agent.sdk.security import validation as security
from motif.agent.sdk.security.config import (
    DEVELOPMENT_RECEIPT_KEY,
    SecurityConfig,
    SecurityConfigurationError,
    SecurityPosture,
    SigningPath,
)
from motif.agent.sdk.security.validation import validate_settings

KEY = b"k" * 32
ROUTE = (OperationKind.TOOL_CALL, "mail", "send")
OTHER_ROUTE = (OperationKind.TOOL_CALL, "mail", "delete")
DEVELOPMENT = SecurityConfig.development()
SECURE = SecurityConfig(posture=SecurityPosture.SECURE)
LAYERS = [PolicyLayer("base")]


class Durable(InMemoryJournal):
    durable = True


def proofs(*, durable: bool) -> Any:
    return SimpleNamespace(replay_guard=SimpleNamespace(durable=durable))


def holder(*, mode: StateMode | None, anchored: bool = False, floor: int = 0) -> Any:
    return SimpleNamespace(
        durable_state=True, state_mode=mode, state_anchored=anchored, minimum_version=floor
    )


def ledger(*routes: tuple[OperationKind, str, str]) -> Any:
    return SimpleNamespace(requirements=SimpleNamespace(requires=lambda route: route in routes))


def path(**changes: Any) -> SigningPath:
    base = SigningPath("receipt", None, None, None, False, DEVELOPMENT_RECEIPT_KEY)
    return replace(base, **changes)


class PublicKeyVerifier:
    symmetric = False


VERIFIER = PublicKeyVerifier()


def settings(config: SecurityConfig, journal: Any = None) -> Callable[[], None]:
    return lambda: validate_settings(config, journal=journal)


def signing(config: SecurityConfig, signing_path: SigningPath) -> Callable[[], None]:
    return lambda: security._validate_signing_path(config, signing_path)


def policy(config: SecurityConfig, layers: Any) -> Callable[[], None]:
    return lambda: security._validate_policy(config, layers)


def approval(config: SecurityConfig, adapters: dict[Any, object]) -> Callable[[], None]:
    return lambda: security._validate_approval(config, adapters)


def environment(config: SecurityConfig, adapters: dict[Any, object]) -> Callable[[], None]:
    return lambda: security._validate_environment(config, adapters)


def development(**changes: Any) -> SecurityConfig:
    return replace(DEVELOPMENT, **changes)


def secure(**changes: Any) -> SecurityConfig:
    return replace(SECURE, **changes)


SUPPLIED = {"environment_verifier": object(), "environment_evidence": lambda: None}

REFUSALS: list[tuple[str, Callable[[], None], str]] = [
    ("short principal key", settings(development(audit_principal_key=b"x")), "at least"),
    (
        "unsigned chains with proofs",
        settings(
            development(
                delegation_proofs=proofs(durable=True), allow_unsigned_delegation_chains=True
            )
        ),
        "contradicts the configured delegation_proofs",
    ),
    (
        "allowed delegations without proofs",
        settings(development(allowed_delegations=cast(Any, object()))),
        "unsigned chains are self-asserted",
    ),
    (
        "unsigned chains alone",
        settings(development(allow_unsigned_delegation_chains=True)),
        "has no effect without allowed_delegations",
    ),
    (
        "volatile guard without proofs",
        settings(development(allow_volatile_replay_guard=True)),
        "has no effect without delegation_proofs",
    ),
    (
        "volatile guard opt-out with a durable guard",
        settings(
            development(delegation_proofs=proofs(durable=True), allow_volatile_replay_guard=True)
        ),
        "contradicts the durable replay guard",
    ),
    (
        "volatile guard in secure",
        settings(secure(delegation_proofs=proofs(durable=False))),
        "need a durable replay guard",
    ),
    (
        "unanchored opt-out without state",
        settings(development(allow_unanchored_state=True)),
        "has no effect without durable state",
    ),
    (
        "unanchored opt-out with a floor",
        settings(
            development(
                policy_holder=holder(mode=StateMode.RESTORE, floor=1), allow_unanchored_state=True
            )
        ),
        "contradicts state that already has a rollback floor",
    ),
    (
        "secure state without a mode",
        settings(secure(policy_holder=holder(mode=None, anchored=True))),
        "state_mode bootstrap or restore",
    ),
    (
        "secure state without a floor",
        settings(secure(policy_holder=holder(mode=StateMode.RESTORE))),
        "has no rollback floor",
    ),
    (
        "static policy in secure",
        settings(secure(allow_static_policy=True)),
        "only permitted with posture=development",
    ),
    (
        "unsealed release in secure",
        settings(secure(allow_unsealed_release=True)),
        "only permitted with posture=development",
    ),
    (
        "development keys in secure",
        settings(secure(allow_development_keys=True)),
        "only permitted with posture=development",
    ),
    (
        "unenforced release in secure",
        settings(secure(allow_unenforced_release=True)),
        "only permitted with posture=development",
    ),
    (
        "journal without a durability",
        settings(DEVELOPMENT, SimpleNamespace()),
        "must declare durable = True or False",
    ),
    (
        "volatile journal in secure",
        settings(SECURE, InMemoryJournal()),
        "a durable journal must be passed explicitly",
    ),
    (
        "volatile opt-out with a durable journal",
        settings(development(allow_volatile_effect_journal=True), Durable()),
        "contradicts the durable journal",
    ),
    (
        "signer without verifier",
        signing(DEVELOPMENT, path(signer=object())),
        "receipt_verifier: must be supplied together",
    ),
    (
        "key with signer and verifier",
        signing(DEVELOPMENT, path(signer=object(), verifier=VERIFIER, key=KEY)),
        "receipt_key: contradicts",
    ),
    (
        "symmetric opt-out with a verifier",
        signing(
            DEVELOPMENT, path(signer=object(), verifier=PublicKeyVerifier(), allow_symmetric=True)
        ),
        "allow_symmetric_receipts: contradicts",
    ),
    (
        "symmetric verifier in secure",
        signing(SECURE, path(signer=object(), verifier=HmacVerifier(KEY))),
        "is symmetric or does not declare itself asymmetric",
    ),
    (
        "symmetric opt-out without a key",
        signing(DEVELOPMENT, path(allow_symmetric=True)),
        "is required with allow_symmetric_receipts",
    ),
    ("no key in secure", signing(SECURE, path()), "an asymmetric receipt_signer"),
    (
        "no key without the development opt-out",
        signing(replace(DEVELOPMENT, allow_development_keys=False), path()),
        "set allow_development_keys=True explicitly",
    ),
    ("symmetric key in secure", signing(SECURE, path(key=KEY)), "is a symmetric key"),
    ("short key", signing(DEVELOPMENT, path(key=b"short")), "must be at least"),
    (
        "the development key",
        signing(DEVELOPMENT, path(key=DEVELOPMENT_RECEIPT_KEY)),
        "publicly known development key",
    ),
    ("no holder in secure", policy(SECURE, None), "is required in the secure posture"),
    (
        "no holder without static opt-out",
        policy(replace(DEVELOPMENT, allow_static_policy=False), LAYERS),
        "unless allow_static_policy is set",
    ),
    ("static policy without layers", policy(DEVELOPMENT, None), "are required with allow_static"),
    (
        "directory without a bundle",
        policy(development(principal_directory=cast(Any, object())), LAYERS),
        "principal_directory: has no effect without a policy bundle",
    ),
    (
        "static opt-out with a holder",
        policy(development(policy_holder=cast(Any, object())), None),
        "contradicts a configured policy_holder",
    ),
    (
        "layers with a holder",
        policy(development(policy_holder=cast(Any, object()), allow_static_policy=False), LAYERS),
        "must not be combined with a policy bundle",
    ),
    (
        "holder without a directory",
        policy(development(policy_holder=cast(Any, object()), allow_static_policy=False), None),
        "principal_directory: is required with a policy bundle",
    ),
    (
        "approval routes without a ledger",
        approval(development(approval_routes=frozenset({ROUTE})), {ROUTE: object()}),
        "required when approval_routes are declared",
    ),
    (
        "ledger requiring nothing",
        approval(development(approval_ledger=ledger()), {ROUTE: object()}),
        "requires approval for none",
    ),
    (
        "approval route without an adapter",
        approval(
            development(
                approval_ledger=ledger(OTHER_ROUTE), approval_routes=frozenset({OTHER_ROUTE})
            ),
            {ROUTE: object()},
        ),
        "has no registered adapter",
    ),
    (
        "approval route the ledger does not require",
        approval(
            development(approval_ledger=ledger(OTHER_ROUTE), approval_routes=frozenset({ROUTE})),
            {ROUTE: object()},
        ),
        "is not required by the approval ledger",
    ),
    (
        "evidence without requirements",
        environment(development(environment_id="prod"), {}),
        "required when environment evidence is supplied",
    ),
    (
        "requirements without a verifier",
        environment(development(environment_requirements={ROUTE: {"tee"}}), {ROUTE: object()}),
        "environment_verifier: is required",
    ),
    (
        "requirements without evidence",
        environment(
            development(environment_requirements={ROUTE: {"tee"}}, environment_verifier=object()),
            {ROUTE: object()},
        ),
        "environment_evidence: is required",
    ),
    (
        "requirements without an id",
        environment(development(environment_requirements={ROUTE: {"tee"}}, **SUPPLIED), {}),
        "environment_id: is required",
    ),
    (
        "requirement without an adapter",
        environment(
            development(environment_requirements={ROUTE: {"tee"}}, environment_id="p", **SUPPLIED),
            {},
        ),
        "has no registered adapter",
    ),
    (
        "requirement that checks nothing",
        environment(
            development(environment_requirements={ROUTE: set()}, environment_id="p", **SUPPLIED),
            {ROUTE: object()},
        ),
        "requires no capability and checks nothing",
    ),
]


@pytest.mark.parametrize(
    ("refused", "expected"),
    [(refused, expected) for _, refused, expected in REFUSALS],
    ids=[name for name, _, _ in REFUSALS],
)
def test_a_contradictory_or_missing_setting_is_refused_by_name(
    refused: Callable[[], None], expected: str
) -> None:
    with pytest.raises(SecurityConfigurationError, match=r"^sdk/security/\w+\.py: ") as caught:
        refused()
    assert expected in str(caught.value)
