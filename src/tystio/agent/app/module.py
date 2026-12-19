from collections.abc import Iterable
from typing import Any

from tystio.agent.app.registry import NAME_PATTERN, Declarations, Registrar
from tystio.agent.sdk.errors import SdkError

MODULE = "app/module.py"


class Module(Registrar):
    def __init__(
        self,
        name: str,
        *,
        requires: Iterable[str] = (),
        calls: Iterable[Any] | None = None,
    ) -> None:
        if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
            raise SdkError(
                f"{MODULE}: name: {name!r} must be lowercase letters, digits and underscores, "
                "starting with a letter"
            )
        super().__init__(name, requires=requires, calls=calls)
        self.name = name

    @property
    def declarations(self) -> Declarations:
        return self._declarations
