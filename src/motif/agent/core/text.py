TRUNCATION_MARK = "…"


def shortened(text: str, max_chars: int) -> str:
    """The text, or its first ``max_chars - 1`` characters and an ellipsis when it is longer."""
    return text if len(text) <= max_chars else text[: max_chars - 1] + TRUNCATION_MARK


__all__ = ["TRUNCATION_MARK", "shortened"]
