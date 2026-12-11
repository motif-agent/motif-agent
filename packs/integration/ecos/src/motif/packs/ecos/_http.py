import re
from collections.abc import Sequence
from typing import Any, Literal

from motif.agent.bridge import http
from motif.agent.core.checks import is_count
from motif.agent.core.digest import strict_json
from motif.agent.sdk import Context
from motif.agent.sdk.errors import install_hint
from motif.packs.ecos import response
from motif.packs.ecos.transport import MAX_RESPONSE_BYTES, ORIGIN

MODULE = "packs/ecos/_http.py"

try:
    import httpx2  # noqa: F401 -- imported only to check that the extra is installed
except ModuleNotFoundError as error:
    raise ModuleNotFoundError(
        f"{MODULE}: httpx2: package is not installed; {install_hint('ecos')}",
        name="httpx2",
    ) from error

HTTP_OK = 200
MAX_WHOLE = 10**9
MAX_COUNT = 1000
DEFAULT_COUNT = 100
SEGMENT = re.compile(r"[A-Za-z0-9_*-]{1,32}")
Language = Literal["kr", "en"]
LANGUAGES = frozenset({"kr", "en"})


def segment(module: str, field: str, value: object) -> str:
    if not isinstance(value, str) or not SEGMENT.fullmatch(value):
        raise ValueError(
            f"{module}: {field}: {value!r} must be 1 to 32 letters, digits, '_', '*' or '-'"
        )
    return value


def address(
    module: str,
    service: str,
    segments: Sequence[str],
    *,
    language: Language,
    first: int,
    count: int,
) -> str:
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError(f"{module}: language: {language!r} must be kr or en")
    if not is_count(first) or not 1 <= first < MAX_WHOLE:
        raise ValueError(f"{module}: first: must be a whole number from 1 to {MAX_WHOLE - 1}")
    if not is_count(count) or not 1 <= count <= MAX_COUNT:
        raise ValueError(f"{module}: count: {count!r} must be from 1 to {MAX_COUNT}")
    last = first + count - 1
    return "/".join(("/api", service, "json", language, str(first), str(last), *segments))


async def get(ctx: Context, provider: str, path: str) -> Any:
    reply = await http.client(ctx, provider).get(ORIGIN + path)
    if reply.status_code != HTTP_OK:
        raise response.ResponseError(f"http {reply.status_code}", "ECOS did not answer 200")
    if len(reply.content) > MAX_RESPONSE_BYTES:
        raise response.ResponseError("too large", f"larger than {MAX_RESPONSE_BYTES} bytes")
    try:
        return strict_json(reply.content)
    except (ValueError, RecursionError):
        raise response.ResponseError("invalid", "the response is not JSON") from None
