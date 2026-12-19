"""Long text cut into consecutive ``document.parse`` pages, each within the page's size."""

from collections.abc import Iterable, Iterator


def split(text: str, limit: int) -> Iterator[str]:
    """Pieces of at most ``limit`` characters, cut at the last newline that fits, else at it."""
    start = 0
    while len(text) - start > limit:
        cut = text.rfind("\n", start + 1, start + limit + 1)
        if cut < 0:
            yield text[start : start + limit]
            start += limit
        else:
            yield text[start:cut]
            start = cut + 1
    yield text[start:]


def numbered(
    module: str, texts: Iterable[str], *, limit: int, pages: int
) -> list[dict[str, object]]:
    """Each text as one or more pages, numbered from 1; more than ``pages`` pages are refused."""
    found: list[dict[str, object]] = []
    for text in texts:
        for piece in split(text, limit):
            if len(found) == pages:
                raise ValueError(
                    f"{module}: pages: more than {pages}, the page limit, of {limit} characters"
                )
            found.append({"number": len(found) + 1, "text": piece})
    return found
