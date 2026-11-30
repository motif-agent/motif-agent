from motif.agent.core.effects import EffectState, IllegalTransition


class SdkError(Exception): ...


class SdkWarning(UserWarning): ...


class EffectIdConflict(IllegalTransition, SdkError):
    def __init__(
        self, message: str, *, effect_id: str | None = None, state: EffectState | None = None
    ) -> None:
        super().__init__(message)
        self.effect_id = effect_id
        self.state = state


class RunIdActive(SdkError): ...


class RunCapacityExceeded(SdkError): ...


class VerifierSignatureError(SdkError): ...
