from dataclasses import dataclass

MODULE = "contracts/validation.py"


@dataclass(frozen=True)
class Validation:
    """``value`` is in its standard form; ``reason`` is None exactly when the value is valid."""

    valid: bool
    value: str
    reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.valid, bool):
            raise ValueError(f"{MODULE}: valid: must be True or False")
        if not isinstance(self.value, str):
            raise ValueError(f"{MODULE}: value: must be a string")
        if self.valid and self.reason is not None:
            raise ValueError(f"{MODULE}: reason: a valid value has no reason")
        if not self.valid and (not isinstance(self.reason, str) or not self.reason):
            raise ValueError(f"{MODULE}: reason: an invalid value needs a reason")


__all__ = ["Validation"]
