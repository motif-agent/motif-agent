import json
import os
import sys
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import replace
from inspect import iscoroutinefunction
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from motif.agent._internal.runtime.policy.holder import PolicyHolder
from motif.agent.app.build import AppParts, build_runtime, check_settings
from motif.agent.app.module import Module
from motif.agent.app.posture import (
    DEVELOPMENT_AUDIT_PATH,
    DEVELOPMENT_BANNER,
    AppSettings,
    PostureRefused,
    SigningKeys,
    development_settings,
    secure_settings,
)
from motif.agent.app.registry import Registrar, ToolDeclaration
from motif.agent.app.trace import development_trace, secure_trace
from motif.agent.devtools.app import AgentApp
from motif.agent.kernel.checks import require_nonempty_text
from motif.agent.kernel.permission import PrincipalDirectory
from motif.agent.kernel.principal import PrincipalContext
from motif.agent.kernel.release import ReleaseResult
from motif.agent.platform.ids import new_id
from motif.agent.ports.audit import AuditSink
from motif.agent.ports.journal import EffectJournal
from motif.agent.sdk.agents.nodes import node_spec_of
from motif.agent.sdk.errors import RuntimeClosed, SdkError
from motif.agent.sdk.execution.adapters import JsonFunction
from motif.agent.sdk.execution.lifecycle import current_run
from motif.agent.sdk.execution.providers import ProviderClients
from motif.agent.sdk.execution.runs import DEFAULT_PRINCIPAL
from motif.agent.sdk.execution.runtime import Runtime
from motif.agent.sdk.execution.sync_loop import SyncLoop
from motif.agent.sdk.profile import Profile
from motif.agent.sdk.release.gate import GateMode
from motif.agent.sdk.security.config import SecurityPosture

MODULE = "app/application.py"

if TYPE_CHECKING:
    from opentelemetry.trace import TracerProvider


def with_profile(
    runtime_options: Mapping[str, Any] | None, profile: Profile | None
) -> Mapping[str, Any] | None:
    if profile is None:
        return runtime_options
    if runtime_options and "profile" in runtime_options:
        raise SdkError(f"{MODULE}: profile: give it as profile=, not also in runtime_options")
    return {**(runtime_options or {}), "profile": profile}


def _shown(value: Any, *, withheld: bool) -> str:
    if withheld:
        return f"withheld in the secure posture ({type(value).__name__})"
    return json.dumps(value, ensure_ascii=False, default=repr)


class App(Registrar):
    def __init__(
        self,
        *,
        policy: PolicyHolder | None = None,
        principals: PrincipalDirectory | None = None,
        keys: SigningKeys | None = None,
        audit: AuditSink | None = None,
        journal: EffectJournal | None = None,
        runtime_options: Mapping[str, Any] | None = None,
        security_options: Mapping[str, Any] | None = None,
        profile: Profile | None = None,
        mode: GateMode = GateMode.ENFORCE,
        summary: bool = True,
        trace: "TracerProvider | None" = None,
    ) -> None:
        settings = secure_settings(
            policy=policy,
            principals=principals,
            keys=keys,
            audit=audit,
            journal=journal,
            mode=mode,
            runtime_options=with_profile(runtime_options, profile),
            security_options=security_options,
            summary=summary,
        )
        self._configure(replace(settings, trace=secure_trace(trace, settings.runtime_options)))

    def _configure(self, settings: AppSettings) -> None:
        check_settings(settings)
        Registrar.__init__(self)
        self._settings = settings
        self._runtime: Runtime | None = None
        self._closed = False
        self._sync = SyncLoop("App")
        self._models: dict[str, JsonFunction] = {}
        self._providers: dict[str, Any] = {}
        self._modules: dict[str, Module] = {}

    @classmethod
    def secure(
        cls,
        *,
        policy: PolicyHolder | None = None,
        principals: PrincipalDirectory | None = None,
        keys: SigningKeys | None = None,
        audit: AuditSink | None = None,
        journal: EffectJournal | None = None,
        runtime_options: Mapping[str, Any] | None = None,
        security_options: Mapping[str, Any] | None = None,
        profile: Profile | None = None,
        mode: GateMode = GateMode.ENFORCE,
        summary: bool = True,
        trace: "TracerProvider | None" = None,
    ) -> "App":
        return cls(
            policy=policy,
            principals=principals,
            keys=keys,
            audit=audit,
            journal=journal,
            runtime_options=runtime_options,
            security_options=security_options,
            profile=profile,
            mode=mode,
            summary=summary,
            trace=trace,
        )

    @classmethod
    def development(
        cls,
        *,
        audit: AuditSink | str | Path | None = DEVELOPMENT_AUDIT_PATH,
        journal: EffectJournal | None = None,
        mode: GateMode = GateMode.ENFORCE,
        require: Iterable[str] = (),
        revisable: Iterable[str] = (),
        runtime_options: Mapping[str, Any] | None = None,
        profile: Profile | None = None,
        banner: bool = True,
        summary: bool = True,
        trace: "bool | str | os.PathLike[str] | TracerProvider | None" = True,
    ) -> "App":
        settings = development_settings(
            audit=audit,
            journal=journal,
            mode=mode,
            require=require,
            revisable=revisable,
            runtime_options=with_profile(runtime_options, profile),
            summary=summary,
        )
        setup = development_trace(
            trace,
            audit_path=settings.audit_path,
            audit_given=audit is not None,
            runtime_options=settings.runtime_options,
        )
        settings = replace(settings, trace=setup)
        app = cls.__new__(cls)
        app._configure(settings)
        if banner:
            print(DEVELOPMENT_BANNER, file=sys.stderr)
        return app

    @property
    def posture(self) -> SecurityPosture:
        return self._settings.posture

    @property
    def audit_path(self) -> Path | None:
        return self._settings.audit_path

    @property
    def span_path(self) -> Path | None:
        return self._settings.trace.path

    @property
    def agents(self) -> tuple[Callable[..., Any], ...]:
        return tuple(self._declarations.agents)

    def _ensure_open(self, what: str) -> None:
        self._refuse_closed(what)
        if self._runtime is not None:
            raise SdkError(
                f"{MODULE}: {what}: the runtime is already built; register everything "
                "before the first run"
            )

    def _admit_tool(self, declaration: ToolDeclaration) -> None:
        if self._settings.development:
            return
        name = declaration.label
        if not declaration.named:
            raise PostureRefused(
                f"{MODULE}: tool: {name}: name='resource.action' is required in the secure "
                "posture; a path taken from the function name changes when it is refactored"
            )
        if not declaration.keyed:
            raise PostureRefused(
                f"{MODULE}: tool: {name}: key=..., key_scope='explicit' or key_scope='call' is "
                "required in the secure posture; without a key a retry is not recognized as the "
                "same effect"
            )

    def model(self, name: str, function: JsonFunction) -> None:
        self._ensure_open("model")
        require_nonempty_text(MODULE, "model", name, error=SdkError)
        if not iscoroutinefunction(function):
            raise SdkError(f"{MODULE}: model: '{name}' must be an async function (async def)")
        if name in self._models:
            raise SdkError(f"{MODULE}: model: '{name}' is already registered")
        self._models[name] = function

    def provider(
        self,
        name: str,
        *,
        origins: Iterable[str],
        kind: Literal["model", "service"],
        transport: Any = None,
        inspect: Callable[[Any], None] | None = None,
    ) -> Any:
        """``kind="model"`` audits calls as model calls, ``"service"`` as service calls."""
        from motif.agent.bridge.transport import MediatedHttp

        self._ensure_open("provider")
        if name in self._providers:
            raise SdkError(f"{MODULE}: provider: '{name}' is already registered")
        provider = MediatedHttp(
            name, origins=origins, kind=kind, transport=transport, inspect=inspect
        )
        self._providers[name] = provider
        return provider

    def include(self, module: Module) -> None:
        self._ensure_open("include")
        if not isinstance(module, Module):
            raise SdkError(f"{MODULE}: include: {module!r} is not a Module")
        if module.name in self._modules:
            raise SdkError(f"{MODULE}: include: module '{module.name}' is already included")
        staged = self._declarations.copy()
        owner = f"include '{module.name}'"
        for declaration in module.declarations.tools:
            self._admit_tool(declaration)
            staged.add_tool(declaration, owner)
        for check in module.declarations.checks:
            staged.add_check(check, owner)
        for function in module.declarations.agents:
            staged.add_agent(function, owner)
        for function in module.declarations.blocks:
            staged.add_block(function, owner)
        self._declarations = staged
        self._modules[module.name] = module

    def _refuse_closed(self, what: str) -> None:
        if self._closed:
            raise RuntimeClosed(f"{MODULE}: {what}: the app is closed; build a new App")

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def runtime(self) -> Runtime:
        if self._runtime is None:
            self._refuse_closed("runtime")
            declarations = self._declarations
            parts = AppParts(
                tools=[declaration.registered for declaration in declarations.tools],
                checks=declarations.checks,
                agents=declarations.agents,
                blocks=declarations.blocks,
                models=self._models,
                providers=list(self._providers.values()),
            )
            self._runtime = build_runtime(self._settings, parts)
        return self._runtime

    async def aclose(self, *, drain_seconds: float | None = None) -> None:
        """Closes the app once; later registrations and runs are refused."""
        self._sync.require_own_loop("aclose")
        if self._closed:
            return
        if self._runtime is None:
            await ProviderClients(list(self._providers.values())).aclose()
        else:
            await self._runtime.aclose(drain_seconds=drain_seconds)
        self._closed = True

    def close(self, *, drain_seconds: float | None = None) -> None:
        """Closes the app from synchronous code, on the loop its synchronous runs used."""
        self._sync.close(lambda: self.aclose(drain_seconds=drain_seconds))

    def agent_app(
        self,
        *,
        version: str | None = None,
        candidates: Mapping[str, tuple[object, ...]] | None = None,
    ) -> AgentApp:
        return AgentApp(
            runtime=self.runtime,
            agents=self.agents,
            candidates=candidates or {},
            version=version,
            audit_path=self.audit_path,
            span_path=self.span_path,
            catalog=tuple(self._declarations.blocks),
        )

    def _entry(self, entry: str | Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        if not isinstance(entry, str):
            return entry
        for function in self._declarations.agents:
            spec = node_spec_of(function)
            if spec is not None and spec.name == entry:
                return function
        names = sorted(
            spec.name for f in self._declarations.agents if (spec := node_spec_of(f)) is not None
        )
        raise SdkError(f"{MODULE}: run: unknown agent '{entry}'; available: {names}")

    def _refuse_nested(self, what: str) -> None:
        running = current_run()
        if running is not None:
            raise SdkError(
                f"{MODULE}: {what}: run '{running.run_id}' is already in progress in this flow, "
                "and a nested run would not be linked to it; call the agent directly with ctx, "
                "or use ctx.delegate"
            )

    async def arun(
        self,
        entry: str | Callable[..., Awaitable[Any]],
        /,
        *,
        run_id: str | None = None,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        **kwargs: Any,
    ) -> Any:
        self._refuse_nested("arun")
        function = self._entry(entry)
        runtime = self.runtime
        identifier = run_id or new_id()
        async with runtime.run(identifier, principal) as context:
            result = await function(context, **kwargs)
        if self._settings.summary:
            self._print_summary(identifier, result)
        return result

    def run(
        self,
        entry: str | Callable[..., Awaitable[Any]],
        /,
        *,
        run_id: str | None = None,
        principal: PrincipalContext = DEFAULT_PRINCIPAL,
        **kwargs: Any,
    ) -> Any:
        self._refuse_nested("run")
        return self._sync.run(
            "run",
            "await app.arun(...)",
            lambda: self.arun(entry, run_id=run_id, principal=principal, **kwargs),
        )

    def _print_summary(self, run_id: str, result: Any) -> None:
        # Why: a caller may receive a released value, but standard output is a record of
        # its own; in the secure posture the summary names the outcome and never the value.
        withheld = not self._settings.development
        print(f"[motif] run {run_id}")
        if isinstance(result, ReleaseResult):
            print(f"decision: {result.decision}")
            print(f"reason: {result.reason}")
            if result.unenforced is not None:
                print(f"unenforced: {result.unenforced}")
            if result.content is not None:
                print(f"value: {_shown(result.value, withheld=withheld)}")
            for diagnostic in result.diagnostics:
                print(f"diagnostic: {diagnostic.code}")
        else:
            print(f"result: {_shown(result, withheld=withheld)}")
        if self.span_path is not None:
            print(f"trace: motif-agent trace --spans {self.span_path} --run {run_id}")
        elif self.audit_path is not None:
            print(f"trace: motif-agent trace --audit {self.audit_path} --run {run_id}")
