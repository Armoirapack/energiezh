"""Envoi des notifications par ntfy (https://ntfy.sh), en JSON (ALR-01)."""

import json
import urllib.request
from collections.abc import Callable
from typing import Any

from energiezh.domain.notification import Notification

type Opener = Callable[..., Any]


class NtfyNotifier:
    def __init__(
        self,
        server: str,
        topic: str,
        *,
        token: str | None = None,
        click_url: str | None = None,
        timeout_s: float = 10.0,
        opener: Opener = urllib.request.urlopen,
    ) -> None:
        self._url = server.rstrip("/") + "/"
        self._topic = topic
        self._token = token
        self._click = click_url
        self._timeout = timeout_s
        self._open = opener

    def payload(self, n: Notification) -> dict[str, Any]:
        body: dict[str, Any] = {
            "topic": self._topic,
            "title": n.title,
            "message": n.message,
            "priority": int(n.priority),
        }
        if n.tags:
            body["tags"] = list(n.tags)
        if self._click:
            body["click"] = self._click
        return body

    def send(self, notification: Notification) -> None:
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = urllib.request.Request(
            self._url,
            data=json.dumps(self.payload(notification)).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        # urlopen lève HTTPError pour une réponse 4xx/5xx, URLError si le serveur est injoignable.
        with self._open(request, timeout=self._timeout):
            pass
