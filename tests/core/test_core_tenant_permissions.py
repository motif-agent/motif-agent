import itertools
from pathlib import Path

import pytest

from app_support import secure_kwargs
from motif.agent import App
from motif.agent.core.mediation.kernel import ExecutionMode, Operation, OperationKind
from motif.agent.core.mediation.permission import (
    SHARED_TENANT,
    PermissionRule,
    ServicePurpose,
    StaticDirectory,
    isolates_tenants,
)
from motif.agent.core.mediation.permission_value import Permission
from motif.agent.core.mediation.principal import PrincipalContext, PrincipalRef
from motif.agent.core.policy.layers import PolicyLayer, combine
from motif.agent.sdk import Context
from motif.agent.sdk.security.config import Protection

SEARCH = Permission("documents", "search")
BOT = PrincipalRef("agent", "bot")
SVC = PrincipalRef("service", "svc")
OPEN_POLICY = combine([PolicyLayer("org")])


def user(name: str) -> PrincipalRef:
    return PrincipalRef("user", name)


def principal(name: str, tenant: str) -> PrincipalContext:
    return PrincipalContext(user(name), BOT, SVC, tenant)


def decide(directory: object, who: PrincipalContext) -> str | None:
    rule = PermissionRule(directory, {}, OPEN_POLICY)  # type: ignore[arg-type]
    operation = Operation(
        OperationKind.TOOL_CALL, who, "documents", "search", "digest", ExecutionMode.DELEGATED
    )
    return rule(operation)


def multi_tenant_directory() -> StaticDirectory:
    return StaticDirectory(
        tenants={
            "tenantA": {user("alice"): frozenset({SEARCH})},
            SHARED_TENANT: {SVC: frozenset({SEARCH}), BOT: frozenset({SEARCH})},
        }
    )


def build(tmp_path: Path, directory: object) -> App:
    kwargs = secure_kwargs(tmp_path)
    kwargs["principals"] = directory
    app = App.secure(**{**kwargs, "summary": False})

    @app.tool(name="documents.search", key_scope="run", key="q")
    async def search(q: str) -> list[str]:
        return [f"doc:{q}"]

    @app.agent
    async def a(ctx: Context, q: str) -> object:
        return await ctx.release(await ctx.tool(search, q))

    return app


async def test_same_user_id_in_other_tenant_is_denied_end_to_end(tmp_path: Path) -> None:
    app = build(tmp_path, multi_tenant_directory())
    released = await app.arun("a", principal=principal("alice", "tenantA"), q="x")
    assert released.value == ["doc:x"]
    with pytest.raises(Exception, match="permission_denied"):
        await app.arun("a", principal=principal("alice", "tenantB"), q="x")
    detail = app.runtime.security_report().state_of(Protection.PERMISSION_POLICY).detail
    assert "tenant isolation enforced by the directory" in detail


def test_single_tenant_directory_keeps_its_behaviour_and_is_reported(tmp_path: Path) -> None:
    legacy = StaticDirectory(
        {user("alice"): frozenset({SEARCH}), SVC: frozenset({SEARCH}), BOT: frozenset({SEARCH})}
    )
    assert decide(legacy, principal("alice", "tenantA")) is None
    assert decide(legacy, principal("alice", "anything")) is None
    assert legacy.tenant_scoped is False
    app = build(tmp_path, legacy)
    detail = app.runtime.security_report().state_of(Protection.PERMISSION_POLICY).detail
    assert "tenant isolation is not enforced by the directory" in detail


def test_unspecified_or_shared_tenant_gets_nothing_from_scoped_directory() -> None:
    directory = multi_tenant_directory()
    assert decide(directory, principal("alice", "")) == "permission_denied"
    assert decide(directory, principal("alice", SHARED_TENANT)) == "permission_denied"
    assert directory.permissions_of(user("alice")) == frozenset()


def test_custom_tenant_aware_directory_is_used() -> None:
    seen: list[tuple[PrincipalRef, str]] = []

    class Iam:
        def permissions_of(self, ref: PrincipalRef) -> frozenset[Permission]:
            raise AssertionError("tenant-blind lookup must not be used")

        def permissions_for(self, ref: PrincipalRef, tenant_id: str) -> frozenset[Permission]:
            seen.append((ref, tenant_id))
            return frozenset({SEARCH}) if tenant_id == "tenantA" else frozenset()

    assert decide(Iam(), principal("alice", "tenantA")) is None
    assert decide(Iam(), principal("alice", "tenantB")) == "permission_denied"
    assert {tenant for _, tenant in seen} == {"tenantA", "tenantB"}


class PerTenantIam:
    def permissions_of(self, ref: PrincipalRef) -> frozenset[Permission]:
        return frozenset()

    def permissions_for(self, ref: PrincipalRef, tenant_id: str) -> frozenset[Permission]:
        return frozenset({SEARCH}) if tenant_id == "tenantA" else frozenset()


class DeclaredIam(PerTenantIam):
    tenant_scoped = True


def test_a_directory_isolates_tenants_only_when_it_declares_so(tmp_path: Path) -> None:
    assert isolates_tenants(PerTenantIam()) is False
    assert isolates_tenants(DeclaredIam()) is True
    assert isolates_tenants(multi_tenant_directory()) is True
    assert isolates_tenants(StaticDirectory({})) is False
    app = build(tmp_path, PerTenantIam())
    detail = app.runtime.security_report().state_of(Protection.PERMISSION_POLICY).detail
    assert "tenant isolation is not enforced by the directory" in detail


def test_an_undeclared_directory_is_still_asked_per_tenant() -> None:
    assert decide(PerTenantIam(), principal("alice", "tenantA")) is None
    assert decide(PerTenantIam(), principal("alice", "tenantB")) == "permission_denied"


async def test_async_directory_still_fails_closed(tmp_path: Path) -> None:
    class AsyncIam:
        async def permissions_for(self, ref: PrincipalRef, tenant_id: str) -> frozenset[Permission]:
            return frozenset({SEARCH})

        async def permissions_of(self, ref: PrincipalRef) -> frozenset[Permission]:
            return frozenset({SEARCH})

    app = build(tmp_path, AsyncIam())
    with pytest.raises(Exception, match="permission_rule_unavailable"):
        await app.arun("a", principal=principal("alice", "tenantA"), q="x")


TENANTS = ("tenantA", "tenantB")
USERS = ("alice", "bob")
CELLS = tuple(itertools.product(TENANTS, USERS))


@pytest.mark.parametrize("granted", list(itertools.product((False, True), repeat=len(CELLS))))
def test_no_grant_crosses_tenants(granted: tuple[bool, ...]) -> None:
    grants: dict[str, dict[PrincipalRef, frozenset[Permission]]] = {
        SHARED_TENANT: {SVC: frozenset({SEARCH}), BOT: frozenset({SEARCH})}
    }
    for (tenant, name), on in zip(CELLS, granted, strict=True):
        if on:
            grants.setdefault(tenant, {})[user(name)] = frozenset({SEARCH})
    directory = StaticDirectory(tenants=grants)
    expected = dict(zip(CELLS, granted, strict=True))
    for tenant, name in itertools.product((*TENANTS, "tenantC"), USERS):
        allowed = decide(directory, principal(name, tenant)) is None
        assert allowed is expected.get((tenant, name), False), (tenant, name)


def test_grants_and_tenants_are_not_mixed() -> None:
    with pytest.raises(ValueError, match="tenants"):
        StaticDirectory({SVC: frozenset({SEARCH})}, tenants={"tenantA": {}})
    with pytest.raises(ValueError, match="tenant"):
        StaticDirectory(tenants={"": {}})


def test_a_tenant_that_is_not_a_string_is_refused_where_it_enters() -> None:
    with pytest.raises(ValueError, match="tenant_id: must be a string"):
        PrincipalContext(user("alice"), BOT, SVC, 7)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="tenant_id: must be a string"):
        ServicePurpose("p", SVC, frozenset(), tenant_id=7)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="tenant_id: must be a string"):
        multi_tenant_directory().permissions_for(user("alice"), None)  # type: ignore[arg-type]
    assert ServicePurpose("p", SVC, frozenset(), tenant_id="tenantA").tenant_id == "tenantA"
