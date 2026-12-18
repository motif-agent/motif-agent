from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app_support import Recorded, secure_kwargs, security_for
from motif.agent import App
from motif.agent.adapters.journal.memory import InMemoryJournal
from motif.agent.kernel.dimensions import AssuranceRegistry
from motif.agent.sdk import Runtime, SdkWarning
from motif.agent.sdk.security.config import SecurityConfigurationError, require_secure_posture


def test_development_runtime_is_refused() -> None:
    with pytest.raises(SecurityConfigurationError, match="posture"):
        require_secure_posture(Runtime.development())


def test_development_app_is_refused() -> None:
    with pytest.raises(SecurityConfigurationError, match="posture"):
        require_secure_posture(App.development(summary=False))


def test_secure_app_passes_and_returns_report(tmp_path: Path) -> None:
    app = App.secure(**{**secure_kwargs(tmp_path), "summary": False})
    report = require_secure_posture(app)
    assert report.weakened is False
    assert require_secure_posture(app.runtime) == report


def test_weakened_secure_runtime_is_refused(tmp_path: Path) -> None:
    weakened = _weakened_runtime(tmp_path)
    assert weakened.security_report().weakened is True
    with pytest.raises(SecurityConfigurationError, match="weakened"):
        require_secure_posture(weakened)


def test_object_without_report_is_refused() -> None:
    with pytest.raises(SecurityConfigurationError):
        require_secure_posture(object())


@pytest.mark.parametrize("value", ["prod", "PRD", " live "])
def test_a_production_alias_refuses_the_development_posture(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MOTIF_ENV", value)
    with pytest.raises(SecurityConfigurationError, match="does not allow the DEVELOPMENT"):
        Runtime.development()


def test_server_launcher_warns_without_declared_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MOTIF_ENV", raising=False)
    monkeypatch.setattr("sys.argv", ["/srv/venv/bin/gunicorn", "app:api"])
    with pytest.warns(SdkWarning, match="server"):
        assert App.development(summary=False).runtime is not None


def test_declared_development_environment_does_not_warn(
    monkeypatch: pytest.MonkeyPatch, recwarn: pytest.WarningsRecorder
) -> None:
    monkeypatch.setenv("MOTIF_ENV", "development")
    monkeypatch.setattr("sys.argv", ["/srv/venv/bin/uvicorn", "app:api"])
    Runtime.development()
    assert not [w for w in recwarn if issubclass(w.category, SdkWarning)]


def test_production_still_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOTIF_ENV", "production")
    with pytest.raises(SecurityConfigurationError):
        Runtime.development()


def _weakened_runtime(tmp_path: Path) -> Runtime:
    kwargs = secure_kwargs(tmp_path)
    security = replace(security_for(kwargs), allow_volatile_effect_journal=True)
    return Runtime.local(
        registry=AssuranceRegistry(),
        verifiers=[],
        security=security,
        journal=InMemoryJournal(),
        audit=Recorded(),
    )


class SilentAboutRestarts(InMemoryJournal):
    pass


def test_a_journal_that_does_not_say_whether_it_is_durable_is_refused(tmp_path: Path) -> None:
    kwargs = secure_kwargs(tmp_path)
    journal: Any = SilentAboutRestarts()
    journal.durable = None
    with pytest.raises(
        SecurityConfigurationError,
        match=r"effect_journal: SilentAboutRestarts must declare durable = True or False",
    ):
        Runtime.local(
            registry=AssuranceRegistry(),
            verifiers=[],
            security=security_for(kwargs),
            journal=journal,
            audit=Recorded(),
        )


def test_only_the_secure_posture_needs_a_waiver_for_a_volatile_journal(tmp_path: Path) -> None:
    from motif.agent.ext.storage.journal import FileEffectJournal
    from motif.agent.sdk.security.config import SecurityConfig
    from motif.agent.sdk.security.validation import validate_settings

    durable = FileEffectJournal(tmp_path / "effects.log")
    try:
        validate_settings(SecurityConfig.development(), journal=InMemoryJournal())
        validate_settings(SecurityConfig.development(), journal=durable)
        secure = security_for(secure_kwargs(tmp_path))
        with pytest.raises(SecurityConfigurationError, match="in-memory journal"):
            validate_settings(secure, journal=InMemoryJournal())
        waived = replace(secure, allow_volatile_effect_journal=True)
        validate_settings(waived, journal=InMemoryJournal())
        with pytest.raises(SecurityConfigurationError, match="contradicts the durable journal"):
            validate_settings(waived, journal=durable)
    finally:
        durable.close()
