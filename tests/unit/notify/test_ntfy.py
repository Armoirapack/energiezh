"""Envoi par ntfy (ALR-01), sans réseau."""

import json
import urllib.request
from typing import Any

import pytest

from energiezh.adapters.notify.ntfy import NtfyNotifier
from energiezh.domain.notification import Notification, Priority


class FakeOpener:
    def __init__(self) -> None:
        self.requests: list[tuple[urllib.request.Request, float]] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> Any:
        self.requests.append((request, timeout))
        return self

    def __enter__(self) -> "FakeOpener":
        return self

    def __exit__(self, *_: object) -> None:
        return None


@pytest.mark.spec("ALR-01")
def test_publication_json() -> None:
    opener = FakeOpener()
    notifier = NtfyNotifier(
        "https://ntfy.example/",
        "energiezh-secret",
        token="tk_abc",
        click_url="https://energiezh.example.ts.net",
        opener=opener,
    )
    notifier.send(Notification("Surplus solaire", "420 W", Priority.HIGH, ("sunny",)))
    ((request, timeout),) = opener.requests
    assert request.full_url == "https://ntfy.example/"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer tk_abc"
    assert json.loads(request.data) == {  # type: ignore[arg-type]
        "topic": "energiezh-secret",
        "title": "Surplus solaire",
        "message": "420 W",
        "priority": 4,
        "tags": ["sunny"],
        "click": "https://energiezh.example.ts.net",
    }
    assert timeout == 10.0


def test_sans_jeton_ni_lien() -> None:
    opener = FakeOpener()
    NtfyNotifier("https://ntfy.sh", "t", opener=opener).send(Notification("A", "B"))
    ((request, _),) = opener.requests
    assert request.get_header("Authorization") is None
    assert json.loads(request.data) == {"topic": "t", "title": "A", "message": "B", "priority": 3}  # type: ignore[arg-type]


def test_erreur_remontee() -> None:
    def failing(request: urllib.request.Request, timeout: float) -> Any:
        raise OSError("injoignable")

    with pytest.raises(OSError, match="injoignable"):
        NtfyNotifier("https://ntfy.sh", "t", opener=failing).send(Notification("A", "B"))
