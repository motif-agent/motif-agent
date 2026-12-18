TRUNCATION_MARK = "…"


def shortened(text: str, max_chars: int) -> str:
    """The text, or its first ``max_chars - 1`` characters and an ellipsis; empty below one."""
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1] + TRUNCATION_MARK if max_chars >= 1 else ""


__all__ = ["TRUNCATION_MARK", "shortened"]
