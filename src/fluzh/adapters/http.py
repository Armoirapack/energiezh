"""Lecture JSON ou texte en HTTPS, sans dépendance (bibliothèque standard), hors de la
boucle."""

import asyncio
import json
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from fluzh import __version__

type JsonGetter = Callable[[str], Awaitable[Any]]
type TextGetter = Callable[[str], Awaitable[str]]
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


class HttpStatusError(OSError):
    """Réponse HTTP en erreur : seul le code est gardé (ni l'URL ni les en-têtes, qui
    peuvent porter une clé)."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


def _get_text(url: str, headers: Mapping[str, str], timeout_s: float) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return bytes(response.read(MAX_BYTES)).decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise HttpStatusError(exc.code) from None


def text_getter(headers: Mapping[str, str], timeout_s: float = 20.0) -> TextGetter:
    """Lecture d'un texte avec des en-têtes fixes (une clé d'accès, par exemple)."""
    fixed = dict(headers)

    async def get(url: str) -> str:
        return await asyncio.to_thread(_get_text, url, fixed, timeout_s)

    return get
