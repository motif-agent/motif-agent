from collections.abc import Callable, Mapping
from typing import Any

HTTP_ACTION = "http"

Inspect = Callable[[Mapping[str, Any]], None]


class RequestRefused(Exception): ...
