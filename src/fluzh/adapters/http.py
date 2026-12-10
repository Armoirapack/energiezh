"""Lecture JSON en HTTPS, sans dépendance (bibliothèque standard), hors de la boucle."""

import asyncio
import json
import urllib.request
from collections.abc import Awaitable, Callable
from typing import Any

from fluzh import __version__

type JsonGetter = Callable[[str], Awaitable[Any]]
USER_AGENT = f"fluzh/{__version__}"
MAX_BYTES = 4 * 1024 * 1024


def _get(url: str, timeout_s: float) -> Any:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return json.loads(response.read(MAX_BYTES))


def json_getter(timeout_s: float = 20.0) -> JsonGetter:
    async def get(url: str) -> Any:
        return await asyncio.to_thread(_get, url, timeout_s)

    return get
